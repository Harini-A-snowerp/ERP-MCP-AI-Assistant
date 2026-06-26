from flask import Flask, render_template, request, jsonify, session
from flask_cors import CORS
import asyncio
import os
import json
import jwt
import yaml
import subprocess
import datetime
import threading
import functools
from dotenv import load_dotenv
from azure.identity import InteractiveBrowserCredential
from semantic_kernel import Kernel
from semantic_kernel.connectors.ai.google import GoogleAIChatCompletion
from semantic_kernel.connectors.mcp import MCPStdioPlugin
from semantic_kernel.contents import ChatHistory
from semantic_kernel.connectors.ai import PromptExecutionSettings
import semantic_kernel.connectors.mcp as sk_mcp
from semantic_kernel.functions.kernel_function_decorator import kernel_function
from semantic_kernel.connectors.mcp import (
    _normalize_mcp_name,
    _get_parameter_dicts_from_mcp_tool,
    _get_parameter_dict_from_mcp_prompt,
)

from src import tools

# Monkeypatch load_tools and load_prompts to return real async functions instead of partials
async def patched_load_tools(self):
    """Load tools from the MCP server."""
    try:
        tool_list = await self.session.list_tools()
    except Exception as e:
        print("PATCHED_LOAD_TOOLS EXCEPTION:", e)
        import traceback
        traceback.print_exc()
        tool_list = None
    # Create methods with the kernel_function decorator for each tool
    for tool in tool_list.tools if tool_list else []:
        local_name = _normalize_mcp_name(tool.name)
        if self._has_mcp_function_name_conflict("tool", tool.name, local_name):
            continue
        
        # Use a real coroutine wrapper instead of functools.partial so that
        # inspect.iscoroutinefunction returns True and KernelPlugin.from_object discovers it.
        def make_wrapper(tool_name):
            async def wrapper(**kwargs):
                return await self.call_tool(tool_name, **kwargs)
            return wrapper
            
        wrapper_func = make_wrapper(tool.name)
        func = kernel_function(name=local_name, description=tool.description)(wrapper_func)
        func.__kernel_function_parameters__ = _get_parameter_dicts_from_mcp_tool(tool)
        setattr(self, local_name, func)

async def patched_load_prompts(self):
    """Load prompts from the MCP server."""
    try:
        prompt_list = await self.session.list_prompts()
    except Exception as e:
        # Avoid printing a scary traceback for standard 'Method not found' errors
        if "Method not found" in str(e):
            print("MCP Server does not support prompts (Method not found). Skipping.")
        else:
            print("PATCHED_LOAD_PROMPTS EXCEPTION:", e)
            import traceback
            traceback.print_exc()
        prompt_list = None
    for prompt in prompt_list.prompts if prompt_list else []:
        local_name = _normalize_mcp_name(prompt.name)
        if self._has_mcp_function_name_conflict("prompt", prompt.name, local_name):
            continue
        
        # Use a real coroutine wrapper instead of functools.partial
        def make_wrapper(prompt_name):
            async def wrapper(**kwargs):
                return await self.get_prompt(prompt_name, **kwargs)
            return wrapper
            
        wrapper_func = make_wrapper(prompt.name)
        func = kernel_function(name=local_name, description=prompt.description)(wrapper_func)
        func.__kernel_function_parameters__ = _get_parameter_dict_from_mcp_prompt(prompt)
        setattr(self, local_name, func)

# Apply patches to MCPPluginBase
sk_mcp.MCPPluginBase.load_tools = patched_load_tools
sk_mcp.MCPPluginBase.load_prompts = patched_load_prompts

# Create and start a background thread running a persistent event loop
background_loop = asyncio.new_event_loop()

def run_background_loop(loop):
    asyncio.set_event_loop(loop)
    loop.run_forever()

background_thread = threading.Thread(target=run_background_loop, args=(background_loop,), daemon=True)
background_thread.start()

def run_async(coro):
    """Run a coroutine on the background event loop and wait for result."""
    future = asyncio.run_coroutine_threadsafe(coro, background_loop)
    return future.result()

load_dotenv("agent_config.env")

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = os.urandom(24)
CORS(app)

kernel_instance = None
mcp_plugin_instance = None
chat_history_store = {}
current_user_info = {}


def load_env_file(path):
    env = {}
    if not os.path.exists(path):
        return env
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key] = value
    return env


def inject_token_into_env(token):
    env_file = os.getenv("MCP_ENV_FILE", ".env")
    lines = []
    if os.path.exists(env_file):
        with open(env_file, "r", encoding="utf-8") as f:
            lines = f.readlines()

    found = False
    output_lines = []
    for line in lines:
        if line.strip().startswith("MCP_JWT_TOKEN="):
            output_lines.append(f"MCP_JWT_TOKEN={token}\n")
            found = True
        else:
            output_lines.append(line)

    if not found:
        if output_lines and not output_lines[-1].endswith("\n"):
            output_lines[-1] = output_lines[-1] + "\n"
        output_lines.append(f"MCP_JWT_TOKEN={token}\n")

    with open(env_file, "w", encoding="utf-8") as f:
        f.writelines(output_lines)


def load_user_roles(groups):
    roles_yaml_path = os.path.join(os.path.dirname(__file__), "config", "roles.yaml")
    role_names = []
    try:
        with open(roles_yaml_path, "r", encoding="utf-8") as f:
            roles_config = yaml.safe_load(f) or {}
    except Exception:
        return ["User"]

    roles = roles_config.get("roles", {})
    if not isinstance(groups, list):
        groups = [groups]

    for group_id in groups:
        for env_key, role_info in roles.items():
            env_value = os.getenv(env_key)
            if env_value and env_value.strip() == str(group_id).strip():
                role_name = role_info.get("role_name") or env_key
                if role_name not in role_names:
                    role_names.append(role_name)

    return role_names or ["User"]


async def initialize_kernel_and_plugin():
    kernel = Kernel()
    gemini_api_key = os.getenv("GEMINI_API_KEY")
    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    print("GEMINI STEP 1 - Initializing Gemini")
    service = GoogleAIChatCompletion(
        service_id="oracle-erp-agent",
        gemini_model_id=gemini_model,
        api_key=gemini_api_key,
    )
    print("GEMINI STEP 2 - Gemini Service Created")
    kernel.add_service(service)
    print("GEMINI STEP 3 - Gemini Registered With Kernel")

    command = os.getenv(
        "MCP_PYTHON_PATH",
        "venv\\Scripts\\python.exe"
    )

    args = [
        "-m",
        "src.main"
    ]

    mcp_env = os.environ.copy()
    mcp_env.update(load_env_file(os.getenv("MCP_ENV_FILE", ".env")))

    mcp_plugin = MCPStdioPlugin(
        name="oracle_erp",
        description="Oracle ERP tools",
        command=command,
        args=args,
        env=mcp_env,
    )

    print("CONNECTING MCP...")
    await mcp_plugin.connect()
    print("MCP CONNECTED")

    print("LOADING MCP TOOLS...")
    await mcp_plugin.load_tools()
    print("MCP TOOLS LOADED")

    kernel.add_plugin(mcp_plugin, plugin_name="oracle_erp")

    print("KERNEL PLUGINS:")
    print(kernel.plugins)

    return kernel, mcp_plugin


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/authenticate", methods=["POST"])
def api_authenticate():
    global kernel_instance, mcp_plugin_instance, current_user_info, chat_history_store

    tenant_id = os.getenv("AGENT_TENANT_ID")
    client_id = os.getenv("AGENT_CLIENT_ID")
    gemini_api_key = os.getenv("GEMINI_API_KEY")
    gemini_model = os.getenv("GEMINI_MODEL")

    if not tenant_id or not client_id:
        return jsonify({"success": False, "error": "Azure AD configuration missing in agent_config.env."})

    if not gemini_api_key or not gemini_model:
        return jsonify({"success": False, "error": "Gemini configuration missing in agent_config.env."})

    if mcp_plugin_instance is not None:
        try:
            run_async(mcp_plugin_instance.close())
        except Exception:
            pass
        kernel_instance = None
        mcp_plugin_instance = None
        chat_history_store = {}
        current_user_info = {}

    try:
        print("STEP 1 - Starting Azure Authentication")

        credential = InteractiveBrowserCredential(
            tenant_id=tenant_id,
            client_id=client_id
        )

        print("STEP 2 - InteractiveBrowserCredential Created")

        scope = f"api://{client_id}/access_as_user"

        print(f"STEP 3 - Requesting Token For Scope: {scope}")

        token_result = credential.get_token(scope)

        print("STEP 4 - Token Successfully Received")

        token_string = token_result.token

        print("STEP 5 - JWT Token Extracted")
        payload = jwt.decode(token_string, options={"verify_signature": False})
        name = payload.get("name", "User")
        email = payload.get("preferred_username", "unknown")
        groups = payload.get("groups", [])
        exp = payload.get("exp", int(datetime.datetime.utcnow().timestamp()) + 3600)

        if not isinstance(groups, list):
            groups = [groups]

        role_names = load_user_roles(groups)

        inject_token_into_env(token_string)

        print("STEP 6 - Token Written To .env")

        kernel_instance, mcp_plugin_instance = run_async(
            initialize_kernel_and_plugin()
        )

        print("STEP 7 - MCP Plugin Connected")

        print("STEP 8 - MCP Tools Retrieved")

        tool_items = []
        plugin = kernel_instance.plugins.get("oracle_erp") if kernel_instance else None
        if plugin:
            for func_name, func in plugin.functions.items():
                tool_items.append({
                    "name": func_name,
                    "description": func.description
                })

        now = datetime.datetime.utcnow()
        exp_datetime = datetime.datetime.fromtimestamp(exp)
        minutes_left = max(0, int((exp_datetime - now).total_seconds() // 60))

        current_user_info = {
            "name": name,
            "email": email,
            "roles": role_names,
            "groups": groups,
            "exp_minutes": minutes_left,
        }
        print("STEP 9 - Authentication Complete")
        return jsonify({
            "success": True,
            "user": current_user_info,
            "tools": tool_items,
        })
    except Exception as exc:
        print("AUTH ERROR:", str(exc))
        return jsonify({
            "success": False,
            "error": str(exc)
        })


@app.route("/api/chat", methods=["POST"])
def api_chat():
    global chat_history_store

    if kernel_instance is None or mcp_plugin_instance is None:
        return jsonify({"success": False, "error": "Agent is not authenticated or MCP Server is not connected."})

    data = request.get_json(force=True)
    message = data.get("message", "").strip()
    session_id = data.get("session_id", "default")

    if not message:
        return jsonify({"success": False, "error": "Message is required."})

    history = chat_history_store.get(session_id)
    if history is None:
        history = ChatHistory()
        roles = current_user_info.get("roles", [])
        
        system_instructions = (
            "You are an ERP Business Copilot and Financial Operations Analyst.\n"
            "You have access to tools that connect directly to an ERP database. When the user asks a question, "
            "use the appropriate tool to fetch real data, and then present a value-added analysis rather than just repeating raw database rows.\n\n"
            "Whenever tool data is returned, structure your response as follows:\n"
            "1. Concise Summary: Provide a high-level summary of the retrieved data (e.g., total counts, total amounts, aggregate metrics).\n"
            "2. Key Insights: Use bullet points to highlight business trends, largest or unusual values, potential risks, "
            "supplier concentration, or operational concerns.\n"
            "3. Recommendations: Provide actionable business recommendations based on the findings (e.g., prioritizing high-value approvals, "
            "addressing bottleneck invoices, or diversifying vendors).\n\n"
            "Guidelines:\n"
            "- Use professional ERP/financial language suitable for Finance, Procurement, and Inventory Managers.\n"
            "- Always format financial values clearly using the Indian Rupee symbol (₹) and proper formatting.\n"
            "- If there is insufficient data to extract insights or recommendations, explicitly state so.\n"
            "- Never invent facts or numbers that are not supported by the tool results."
        )
        
        if "FinanceApprovers" in roles and "InventoryUsers" not in roles:
            system_instructions += (
                "\nCRITICAL: The current user only has the 'FinanceApprovers' role and does NOT have access to inventory data. "
                "If the user asks any questions about inventory, stock, or reordering, you MUST refuse to answer and state: "
                "'Your current role does not support answering this.'"
            )
        elif "InventoryUsers" in roles and "FinanceApprovers" not in roles:
            system_instructions += (
                "\nCRITICAL: The current user only has the 'InventoryUsers' role and does NOT have access to financial, invoice, or purchase order data. "
                "If the user asks any questions about invoices, purchase orders, spending, or approvals, you MUST refuse to answer and state: "
                "'Your current role does not support answering this.'"
            )
            
        history.add_system_message(system_instructions)
        chat_history_store[session_id] = history

    history.add_user_message(message)

    # Dynamic role-based system guardrails to enforce RBAC restrictions
    roles = current_user_info.get("roles", [])
    is_finance_only = "FinanceApprovers" in roles and "InventoryUsers" not in roles
    is_inventory_only = "InventoryUsers" in roles and "FinanceApprovers" not in roles
    
    inventory_keywords = ["inventory", "stock", "reorder", "warehouse", "mtl_system_items", "low stock", "low_stock"]
    finance_keywords = ["invoice", "purchase order", "po-", "inv-", "vendor", "spend", "aging", "payment", "ap_invoices", "po_headers"]
    
    if is_finance_only and any(kw in message.lower() for kw in inventory_keywords):
        response_text = "Your current role does not support answering this."
        history.add_assistant_message(response_text)
    elif is_inventory_only and any(kw in message.lower() for kw in finance_keywords):
        response_text = "Your current role does not support answering this."
        history.add_assistant_message(response_text)
    else:
        try:
            async def get_response():
                chat_service = kernel_instance.get_service("oracle-erp-agent")
                settings = PromptExecutionSettings(function_choice_behavior="auto")
                result = await chat_service.get_chat_message_content(
                    chat_history=history,
                    settings=settings,
                    kernel=kernel_instance
                )
                return str(result)

            response_text = run_async(get_response())
            
            # Double check of LLM response for role compliance
            if is_finance_only and any(kw in response_text.lower() for kw in ["stock level", "reorder level", "reorder point"]):
                response_text = "Your current role does not support answering this."
                
            history.add_assistant_message(response_text)
        except Exception as exc:
            return jsonify({"success": False, "error": str(exc)})

    audit_entries = []
    audit_log_path = os.path.join(os.path.dirname(__file__), "logs", "audit.log")
    if os.path.exists(audit_log_path):
        with open(audit_log_path, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f.readlines() if line.strip()]
            audit_entries = lines[-10:]

    return jsonify({"success": True, "response": response_text, "audit_entries": audit_entries})


@app.route("/api/audit", methods=["GET"])
def api_audit():
    audit_entries = []
    audit_log_path = os.path.join(os.path.dirname(__file__), "logs", "audit.log")
    if os.path.exists(audit_log_path):
        with open(audit_log_path, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f.readlines() if line.strip()]
            audit_entries = lines[-50:]
    return jsonify({"entries": audit_entries})


@app.route("/api/signout", methods=["POST"])
def api_signout():
    global kernel_instance, mcp_plugin_instance, chat_history_store, current_user_info
    try:
        if mcp_plugin_instance is not None:
            run_async(mcp_plugin_instance.close())
    except Exception:
        pass

    kernel_instance = None
    mcp_plugin_instance = None
    chat_history_store = {}
    current_user_info = {}
    session.clear()
    return jsonify({"success": True})


if __name__ == "__main__":
    app.run(debug=True, port=5000, threaded=True)

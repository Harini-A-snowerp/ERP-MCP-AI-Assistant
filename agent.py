"""
# HOW TO RUN:
# 1. Fill in agent_config.env with your values:
#    - AGENT_TENANT_ID (from Azure AD)
#    - AGENT_CLIENT_ID (from Azure AD)
#    - OPENAI_API_KEY (from OpenAI platform)
#
# 2. Make sure Oracle XE container is running:
#    docker start oracle-xe
#
# 3. Make sure venv is activated:
#    venv\\Scripts\\activate
#
# 4. Install dependencies:
#    pip install -r requirements.txt
#
# 5. Run the agent:
#    python agent.py
#
# A browser will open for Microsoft login.
# After login the agent will connect to your
# MCP Server and you can chat in plain English.
"""

import asyncio
import os
import sys
import json
import subprocess
from dotenv import load_dotenv
from datetime import datetime

try:
    from azure.identity import InteractiveBrowserCredential
except Exception:
    InteractiveBrowserCredential = None

try:
    import jwt
except Exception:
    jwt = None

try:
    from semantic_kernel import Kernel
    from semantic_kernel.connectors.ai.google import GoogleAIChatCompletion
    from semantic_kernel.connectors.mcp import MCPStdioPlugin
    from semantic_kernel.contents import ChatHistory
    from semantic_kernel.connectors.ai import PromptExecutionSettings
except Exception:
    try:
        from semantic_kernel import Kernel
        from semantic_kernel.connectors.ai.google import GoogleAIChatCompletion
        from semantic_kernel.connectors.mcp import MCPStdioPlugin
        from semantic_kernel.contents import ChatHistory
        from semantic_kernel.connectors.ai import PromptExecutionSettings
    except Exception:
        Kernel = None
        GoogleAIChatCompletion = None
        MCPStdioPlugin = None
        ChatHistory = None
        PromptExecutionSettings = None

# Load agent-specific config
load_dotenv("agent_config.env")

# Constants from environment
TENANT_ID = os.getenv("AGENT_TENANT_ID")
CLIENT_ID = os.getenv("AGENT_CLIENT_ID")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
MCP_SERVER_SCRIPT = os.getenv("MCP_SERVER_SCRIPT", "src/main.py")
MCP_PYTHON_PATH = os.getenv("MCP_PYTHON_PATH", "venv\\Scripts\\python.exe")
MCP_ENV_FILE = os.getenv("MCP_ENV_FILE", ".env")
AGENT_DEBUG = os.getenv("AGENT_DEBUG", "false").lower() == "true"


async def authenticate_with_azure() -> str:
    print("\n" + "=" * 60)
    print("ORACLE ERP MCP SERVER - ENTERPRISE AGENT")
    print("=" * 60)
    print("\n[STEP 1/4] Authenticating with Azure AD...")
    print("A browser window will open for Microsoft login.")
    print("Please sign in with your company credentials.\n")

    if InteractiveBrowserCredential is None:
        print("[ERROR] azure.identity not available. Install azure-identity.")
        sys.exit(1)

    credential = InteractiveBrowserCredential(tenant_id=TENANT_ID, client_id=CLIENT_ID)

    scope = f"api://{CLIENT_ID}/.default"

    try:
        loop = asyncio.get_event_loop()
        token_result = await loop.run_in_executor(None, lambda: credential.get_token(scope))
        token_string = token_result.token
    except Exception as e:
        print(f"[ERROR] Azure AD login failed: {str(e)}")
        print("[ERROR] Check your tenant and client IDs and network connectivity.")
        sys.exit(1)

    if jwt is not None:
        try:
            payload = jwt.decode(token_string, options={"verify_signature": False})
        except Exception:
            payload = {}
    else:
        payload = {}

    print("[AUTH] Login successful!")
    print(f"[AUTH] Welcome: {payload.get('name', 'User')}")
    print(f"[AUTH] Email: {payload.get('preferred_username', 'unknown')}")
    groups = payload.get('groups', []) if isinstance(payload, dict) else []
    print(f"[AUTH] Groups found in token: {len(groups)}")
    for group in groups:
        print(f"        → {group}")

    return token_string


def inject_token_into_env(token: str):
    print("\n[STEP 2/4] Injecting token into MCP Server config...")

    if not os.path.exists(MCP_ENV_FILE):
        print(f"[ERROR] MCP env file not found at {MCP_ENV_FILE}")
        sys.exit(1)

    try:
        with open(MCP_ENV_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except Exception as e:
        print(f"[ERROR] Failed to read MCP env file: {str(e)}")
        sys.exit(1)

    found = False
    new_lines = []
    for line in lines:
        if line.strip().startswith("MCP_JWT_TOKEN="):
            new_lines.append(f"MCP_JWT_TOKEN={token}\n")
            found = True
        else:
            new_lines.append(line)

    if not found:
        if not new_lines or not new_lines[-1].endswith("\n"):
            new_lines.append("\n")
        new_lines.append(f"MCP_JWT_TOKEN={token}\n")

    try:
        with open(MCP_ENV_FILE, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
    except Exception as e:
        print(f"[ERROR] Failed to write MCP env file: {str(e)}")
        sys.exit(1)

    token_preview = token[:30] + "..."
    print(f"[ENV] Token injected: {token_preview}")
    print(f"[ENV] MCP Server will use this token for validation")


def create_ai_service():
    if GEMINI_API_KEY and GEMINI_MODEL:
        if GoogleAIChatCompletion is None:
            return None
        return GoogleAIChatCompletion(
            service_id="oracle-erp-agent",
            gemini_model_id=GEMINI_MODEL,
            api_key=GEMINI_API_KEY,
        )

    return None


async def build_kernel():
    print("\n[STEP 3/4] Building AI Agent with Semantic Kernel...")

    if Kernel is None:
        print("[ERROR] semantic-kernel not available. Install semantic-kernel.")
        sys.exit(1)

    kernel = Kernel()

    # Add AI Chat Service
    service = create_ai_service()
    if service is None:
        print("[ERROR] No AI configuration found.")
        print("[ERROR] Set GEMINI_API_KEY and GEMINI_MODEL in agent_config.env.")
        sys.exit(1)
    kernel.add_service(service)
    print(f"[AGENT] AI Model: {GEMINI_MODEL}")

    # Connect to MCP Server using MCPStdioPlugin
    command = MCP_PYTHON_PATH
    args = [MCP_SERVER_SCRIPT]

    mcp_env = os.environ.copy()
    try:
        with open(MCP_ENV_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                mcp_env[k] = v
    except Exception as e:
        print(f"[ERROR] Failed to load MCP env file: {str(e)}")
        sys.exit(1)

    mcp_plugin = MCPStdioPlugin(
        name="oracle_erp",
        description="Oracle ERP tools for procurement, finance and inventory",
        command=command,
        args=args,
        env=mcp_env,
    )

    try:
        await mcp_plugin.connect()
    except Exception as e:
        print(f"[ERROR] Failed to start MCP Server plugin: {str(e)}")
        print("[ERROR] Ensure the MCP server script and python path are correct.")
        sys.exit(1)

    kernel.add_plugin(mcp_plugin, plugin_name="oracle_erp")
    print("[MCP] Connected to Oracle ERP MCP Server")

    try:
        tools = await mcp_plugin.get_tools()
        print(f"[MCP] Available tools for your role: {len(tools)}")
        for tool in tools:
            print(f"       → {tool.name}")
    except Exception:
        print("[MCP] Unable to enumerate tools from MCP plugin")

    return kernel, mcp_plugin


async def run_chat_loop(kernel):
    print("\n[STEP 4/4] Agent ready!")
    print("=" * 60)
    print("ORACLE ERP AI ASSISTANT")
    print("Type your questions in plain English.")
    print("Type 'quit' or 'exit' to stop.")
    print("Type 'help' to see example prompts.")
    print("=" * 60 + "\n")

    history = ChatHistory() if ChatHistory is not None else None

    system_message = (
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

    if history is not None:
        try:
            history.add_system_message(system_message)
        except Exception:
            pass

    help_text = """
Example prompts you can try:
  → Show me all open purchase orders
  → Show me all pending invoices
  → Which inventory items are low on stock?
  → Generate the invoice aging report
  → Check if invoice INV-2024-001 matches its PO
  → Show me vendor spend analysis
  → Generate the inventory reorder report
  → Approve invoice INV-2024-001
  → Get purchase order PO-2024-001
"""

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n[AGENT] Goodbye! Session ended.")
            break

        if not user_input:
            continue

        if user_input.lower() in ("quit", "exit"):
            print("\n[AGENT] Goodbye! Session ended.")
            break

        if user_input.lower() == "help":
            print(help_text)
            continue

        if history is not None:
            try:
                history.add_user_message(user_input)
            except Exception:
                pass

        print("\n[AGENT] Thinking...\n")

        try:
            settings = PromptExecutionSettings(function_choice_behavior="auto") if PromptExecutionSettings is not None else None

            # Attempt to let the kernel decide and call tools automatically
            if hasattr(kernel, "invoke"):
                response = await kernel.invoke(user_input, chat_history=history, settings=settings)
                response_text = str(response)
            else:
                # Fallback: try to call the OpenAI service directly
                response_text = "[ERROR] Unable to invoke kernel. Check semantic-kernel installation."

            print(f"Assistant: {response_text}\n")

            if history is not None:
                try:
                    history.add_assistant_message(response_text)
                except Exception:
                    pass

        except Exception as e:
            print(f"[ERROR] Failed to get response: {str(e)}")
            print("[AGENT] You can try another query or 'help' for examples.")
            continue


async def main():
    now = datetime.utcnow().isoformat()
    print(f"[AGENT] Starting Oracle ERP Agent at {now} UTC")

    # Validation checks
    if not TENANT_ID:
        print("[ERROR] AGENT_TENANT_ID is not set in agent_config.env")
        print("[ERROR] Please fill in agent_config.env before running")
        sys.exit(1)

    if not CLIENT_ID:
        print("[ERROR] AGENT_CLIENT_ID is not set in agent_config.env")
        print("[ERROR] Please fill in agent_config.env before running")
        sys.exit(1)

    if not GEMINI_API_KEY:
        print("[ERROR] GEMINI_API_KEY is not set in agent_config.env")
        print("[ERROR] Please fill in agent_config.env before running")
        sys.exit(1)

    if not GEMINI_MODEL:
        print("[ERROR] GEMINI_MODEL is not set in agent_config.env")
        print("[ERROR] Please fill in agent_config.env before running")
        sys.exit(1)

    if not os.path.exists(MCP_SERVER_SCRIPT):
        print(f"[ERROR] MCP server script not found: {MCP_SERVER_SCRIPT}")
        print("[ERROR] Please ensure MCP_SERVER_SCRIPT points to src/main.py")
        sys.exit(1)

    if not os.path.exists(MCP_PYTHON_PATH):
        print(f"[ERROR] MCP python executable not found: {MCP_PYTHON_PATH}")
        print("[ERROR] Please ensure MCP_PYTHON_PATH points to your venv python executable")
        sys.exit(1)

    try:
        token = await authenticate_with_azure()
        inject_token_into_env(token)
        kernel, mcp_plugin = await build_kernel()

        try:
            await run_chat_loop(kernel)
        finally:
            try:
                await mcp_plugin.disconnect()
                print("[AGENT] MCP Server connection closed.")
            except Exception:
                pass

    except Exception as e:
        print(f"[ERROR] Agent failed: {str(e)}")
        print("[ERROR] Check configuration, network connectivity, and required packages.")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

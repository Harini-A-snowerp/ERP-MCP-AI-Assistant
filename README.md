# Oracle ERP AI Copilot & Assistant

An intelligent enterprise copilot and financial operations assistant powered by **Google Gemini API (Gemini 2.5 Flash)**, **Semantic Kernel**, and **Model Context Protocol (MCP)**. This system enables users to query Oracle ERP data in real-time, generate financial insights, and execute approvals securely through configuration-driven REST or SOAP connectors.

---

## 🚀 Key Features

* **AI Business Insights & Copilot**: Moving beyond database reporting, the assistant provides summaries, business trends, risk assessments, and recommendations using Indian Rupee (₹) formatting.
* **Architecture segregation**:
  * **READ Operations**: Queries the Oracle ERP reporting database directly in real-time.
  * **WRITE Operations**: Abstracted through an integration connector layer, routing updates via enterprise-compliant **REST/SOAP APIs** rather than raw database writes.
* **Live Audit Log**: Track server events, database actions, and API requests directly in the web UI.
* **Role-Based Access Control (RBAC)**: Supports roles like `FinanceApprovers` and `InventoryUsers` with secure token validation and custom schema queries.
* **Mock ERP Server**: Simulated Flask backend on port `8080` to emulate external ERP system behaviors.

---

## 🛠️ Tech Stack

* **Frontend**: HTML5, Vanilla CSS, JavaScript
* **Backend**: Flask
* **AI Core**: Semantic Kernel (Python SDK) & Google Gemini API (`gemini-2.5-flash`)
* **Database**: Oracle XE Database (run via Docker)
* **Integrations**: MCP (Model Context Protocol), SOAP XML, REST JSON APIs

---

## 📖 Quick Start

Detailed setup instructions, including database creation script and dummy datasets, can be found in [RUNNING_GUIDE.md](RUNNING_GUIDE.md).

### 1. Database
Start the Oracle DB container:
```bash
docker run -d --name oracle-xe -p 1521:1521 -e ORACLE_PASSWORD=erp_pass gvenzl/oracle-xe:21-slim
```
*(Connect to the container as user `erp_test` and run the DDL schema in [RUNNING_GUIDE.md](RUNNING_GUIDE.md) to seed the data).*

### 2. Install Dependencies
```bash
python -m venv venv
venv\Scripts\activate.bat
pip install -r requirements.txt
```

### 3. Running the system
Open two separate terminals and run:

* **Terminal 1 (Mock ERP Backend)**:
  ```bash
  venv\Scripts\python mock_erp.py
  ```
* **Terminal 2 (Flask UI Frontend)**:
  ```bash
  venv\Scripts\python app.py
  ```

Once running, navigate to `http://localhost:5000` in your web browser and click **Login with Microsoft Azure AD**.

---

## ⚙️ Configuration

* **`config/erp_config.yaml`**: Set `connector_type: rest` or `connector_type: soap` to swap between integration protocols dynamically.
* **`.env`**: Configure database credentials, Azure tenant/client IDs, and API keys.
* **`agent_config.env`**: Configure Gemini API key and model paths.

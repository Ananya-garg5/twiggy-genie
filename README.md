# Twiggy Genie

An AI-powered food ordering assistant that converts natural-language requests into restaurant discovery, menu selection, cart management, and secure order placement.

Twiggy Genie combines a React frontend, FastAPI commerce backend, Model Context Protocol (MCP) server, and Gemini-powered conversational agent.

## Features

- **Restaurant discovery:** Search restaurants and menus using city and food preferences.
- **Personalized profiles:** Store city, dietary preference, allergens, address, and default budget.
- **Conversational ordering:** Interpret natural-language requests and support multi-turn conversations.
- **Cart management:** Add, update, and remove items while enforcing restaurant consistency.
- **Secure checkout:** Preview orders and require a valid, unexpired confirmation ID before placement.
- **Order tracking:** Track order status and cancel eligible orders.
- **Guardrails:** Enforce dietary restrictions, allergen restrictions, budget checks, and large-order confirmation in backend code.
- **MCP integration:** Expose commerce operations as typed MCP tools.

## Technology Stack

| Component | Technologies |
|---|---|
| Frontend | React, Vite, JavaScript |
| Backend | Python, FastAPI, SQLAlchemy, Pydantic |
| Agent | Google Gemini API |
| Tool integration | Model Context Protocol (MCP) |
| Database | PostgreSQL or SQLite |
| Styling and UI | CSS, Lucide React, React Markdown |

## Architecture

The system has four main components:

1. **React frontend:** Collects user requests, displays recommendations, manages profile preferences, and renders cart and order information.
2. **FastAPI backend:** Handles authentication tokens, profile management, restaurant discovery, cart operations, checkout, and order lifecycle.
3. **MCP server:** Exposes commerce operations to the agent through authenticated MCP tools.
4. **Genie agent:** Uses Gemini tool calling and MCP to interpret requests, retrieve information, and execute permitted actions.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the detailed design and request flow.

## Project Structure

```text
Twiggy_Genie/
├── agent/
│   ├── agent.py
│   ├── prompts.py
│   └── web_agent.py
├── backend/
│   ├── main.py
│   ├── auth.py
│   ├── chat.py
│   ├── database.py
│   ├── models.py
│   ├── schemas.py
│   ├── mcp_server.py
│   ├── seed_data.py
│   └── services/
│       ├── cancellation_service.py
│       ├── cart_service.py
│       ├── guardrails.py
│       ├── order_service.py
│       ├── order_simulator.py
│       └── restaurant_service.py
├── data/
│   ├── restaurants.csv
│   ├── dishes.csv
│   └── intents.json
├── evaluation/
│   ├── setup_eval_db.py
│   ├── run_agent_eval.py
│   ├── scoring.py
│   └── test_*.py
├── frontend/
│   ├── src/
│   └── package.json
├── tests/
│   └── manual/
├── .env.example
├── .gitignore
├── README.md
└── ARCHITECTURE.md
```

## Prerequisites

- Python 3.11 or compatible version
- Node.js and npm
- Google Gemini API key
- PostgreSQL for a PostgreSQL deployment, or SQLite for local evaluation

## Installation

### 1. Clone the repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd Twiggy_Genie
```

### 2. Create and activate a Python environment

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install Python dependencies

```powershell
python -m pip install -r backend/requirements.txt
```

### 4. Install frontend dependencies

```powershell
cd frontend
npm install
cd ..
```

### 5. Configure environment variables

Create a local `.env` file using `.env.example` as a template.

Required configuration:

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=twiggy_genie
DB_USER=twiggy_app
DB_PASSWORD=your_database_password

GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite

MCP_SERVER_URL=http://127.0.0.1:8001/mcp
MCP_PORT=8001
```

Never commit `.env` or real API credentials.

The application supports an explicitly configured `DATABASE_URL`. When provided, it takes precedence over the PostgreSQL connection settings.

Example SQLite URL:

```text
sqlite:///E:/Twiggy_Genie/data/twiggy_eval.db
```

### 6. Initialize the local evaluation database

For a fresh checkout, initialize the SQLite evaluation database:

```powershell
python -m evaluation.setup_eval_db
```

This creates the database schema and imports restaurant and dish data from the CSV files.

**Important:** Run this only when initializing a fresh evaluation database. Do not run it against an existing database containing user, cart, or order fixtures.

For the local SQLite application setup, configure the same database URL for both the backend and MCP server.

## Running the Application

Start the services in separate terminals.

### Terminal 1: FastAPI backend

```powershell
$env:DATABASE_URL = "sqlite:///E:/Twiggy_Genie/data/twiggy_eval.db"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Backend:

```text
http://127.0.0.1:8000
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

### Terminal 2: MCP server

```powershell
$env:DATABASE_URL = "sqlite:///E:/Twiggy_Genie/data/twiggy_eval.db"
$env:MCP_PORT = "8001"
python -m backend.mcp_server
```

MCP endpoint:

```text
http://127.0.0.1:8001/mcp
```

The backend and MCP server must use the same database for consistent user, cart, and order state.

### Terminal 3: React frontend

```powershell
cd frontend
npm run dev
```

Frontend:

```text
http://localhost:5173
```

The frontend communicates with the backend at `http://127.0.0.1:8000`.

## Authentication and Token Generation

The application provides an evaluation-token endpoint that creates an authenticated user and returns a bearer token.

### Generate a token

```http
POST /api/eval/token
Content-Type: application/json
```

Example request:

```json
{
  "city": "Bengaluru",
  "diet": "veg",
  "allergens": ["peanut", "dairy"],
  "budget": 1000
}
```

Example response:

```json
{
  "token": "<generated_access_token>",
  "token_type": "bearer",
  "expires_in": 86400
}
```

Use the returned token in protected REST and MCP requests:

```http
Authorization: Bearer <generated_access_token>
```

The token identifies the user whose profile, cart, and orders are accessed.

## MCP Tools

The MCP server exposes the following tools:

| Tool | Purpose |
|---|---|
| `search_restaurants` | Discover restaurants |
| `get_menu` | Retrieve a restaurant menu |
| `get_my_profile` | Retrieve authenticated user preferences |
| `add_to_cart` | Add a dish to the cart |
| `view_cart` | Retrieve cart contents |
| `update_cart_item` | Update item quantity |
| `remove_from_cart` | Remove an item |
| `preview_order` | Validate and preview checkout |
| `place_order` | Place an order using a valid confirmation ID |
| `track_order` | Retrieve order status |
| `cancel_order` | Cancel an eligible order |

All user-specific MCP operations use the bearer token supplied in the HTTP request.

## Order Confirmation and Security

Order placement follows a preview-and-confirm workflow:

1. The user builds a cart.
2. The agent requests an order preview.
3. The backend validates the cart, restaurant availability, dietary restrictions, allergens, and budget.
4. The backend generates a confirmation ID with an expiry and stores its associated state.
5. The user explicitly confirms the order.
6. The backend validates the confirmation ID, ownership, expiry, and cart snapshot before placing the order.

The backend does not rely solely on the agent prompt to enforce checkout restrictions.

Large orders exceeding ₹2,000 require an additional confirmation flag.

## REST API Overview

| Endpoint | Method | Purpose |
|---|---|---|
| `/health` | GET | Health check |
| `/db-health` | GET | Database connectivity |
| `/api/eval/token` | POST | Create evaluation user and token |
| `/api/me` | GET | Retrieve profile |
| `/api/me` | PUT | Update profile |
| `/api/restaurants` | GET | Search restaurants |
| `/api/restaurants/{restaurant_id}/menu` | GET | Retrieve menu |
| `/api/cart/items` | POST | Add cart item |
| `/api/cart` | GET | Retrieve cart |
| `/api/orders/preview` | POST | Preview checkout |
| `/api/orders/place` | POST | Place order |
| `/api/orders/{order_id}` | GET | Track order |
| `/api/orders/{order_id}/advance` | POST | Advance simulated order status |
| `/api/orders/{order_id}/cancel` | POST | Cancel order |
| `/api/chat` | POST | Conversational agent |
| `/api/chat/session` | GET | Retrieve chat session |
| `/api/chat/session` | DELETE | Clear chat session |

## Testing

Run the backend security and guardrail suites from the project root:

```powershell
python -m evaluation.test_guardrails
python -m evaluation.test_order_security
python -m evaluation.test_mcp_security
python -m evaluation.test_mcp_isolation
```

The MCP security and isolation tests require their respective running MCP server and test-token configuration.

The following results were obtained during development:

| Test suite | Tests passed |
|---|---:|
| Guardrails | 9/9 |
| Order security | 6/6 |
| MCP security | 6/6 |
| MCP isolation | 4/4 |
| **Total** | **25/25** |

These are previously completed test results, not a claim that every possible integration or hidden evaluation test passes.

### Agent evaluation

The evaluation runner is located at:

```text
evaluation/run_agent_eval.py
```

It currently processes five intents per run. It records execution latency and constraint-scoring information.

Task-success rate and actual Gemini API cost are not currently reported as complete evaluation metrics.

The evaluation MCP server is configured separately on port `8002` by the runner. Start an isolated MCP instance on that port, connected to the evaluation database, before running the agent evaluation.

## Frontend Quality Checks

From the `frontend` directory:

```powershell
npm run lint
npm run build
```

Both lint and production build completed successfully during development.

## Current Scope and Limitations

- Authentication uses generated evaluation bearer tokens rather than a complete email/password account system.
- Order progression is simulated rather than connected to a real restaurant delivery network.
- Agent evaluation currently runs a limited five-intent batch by default.
- Gemini API access requires a valid API key.
- Restaurant and dish availability is based on the supplied dataset.

## Security and Repository Hygiene

The repository excludes:

- Environment files and API credentials
- Local SQLite databases
- Evaluation bearer tokens
- Python virtual environments and caches
- Frontend `node_modules` and build output
- Temporary evaluation result files

Do not commit credentials, generated tokens, or local database files.

## License

Add an appropriate license before distributing or reusing this project publicly.

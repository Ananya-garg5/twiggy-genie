# Twiggy Genie — Architecture

## 1. System Overview

Twiggy Genie is a conversational food-ordering system composed of four primary layers:

- React frontend
- FastAPI commerce backend
- MCP tool server
- Gemini-powered Genie agent

The frontend communicates with FastAPI. The agent communicates with the MCP server through MCP Streamable HTTP transport. The backend and MCP server access the same persistent database for normal application operations.

The system separates natural-language understanding from commerce operations. The agent interprets user requests and selects tools, while authenticated backend services enforce business rules and perform data modifications.

## 2. High-Level Architecture

```mermaid
flowchart TD
    U[User] --> FE[React + Vite Frontend]
    FE --> API[FastAPI Backend]
    API --> AUTH[Bearer Token Authentication]
    API --> CHAT[Chat Session Router]
    CHAT --> AGENT[Genie Web Agent]
    AGENT --> GEMINI[Google Gemini API]
    AGENT --> MCP[MCP Client]
    MCP --> SERVER[MCP Streamable HTTP Server]
    SERVER --> SERVICES[Commerce Services]
    API --> SERVICES
    SERVICES --> DB[(SQLAlchemy Database)]
```

## 3. Component Responsibilities

### 3.1 Frontend

Location: `frontend/src/`

Responsibilities:

- Collect natural-language food requests.
- Create evaluation sessions.
- Display agent responses and recommendations.
- Manage user preferences.
- Display cart and order information.
- Communicate with the FastAPI backend.

The frontend uses React and Vite.

### 3.2 FastAPI Backend

Location: `backend/`

Main entry point: `backend/main.py`

Responsibilities:

- Generate evaluation access tokens.
- Authenticate protected REST requests.
- Retrieve and update user profiles.
- Search restaurants and retrieve menus.
- Manage carts.
- Preview and place orders.
- Track and cancel orders.
- Advance simulated order status.

The backend uses SQLAlchemy for persistence and Pydantic for request validation.

**Authentication scope:** The current implementation supports evaluation bearer-token creation and authenticated user operations. It does not implement a complete password-based sign-up and login system.

### 3.3 Genie Agent

Location: `agent/`

Important files:

- `agent.py`: Gemini model interaction, tool definitions, MCP tool execution, and conversation logic.
- `web_agent.py`: Persistent web-agent session management.
- `prompts.py`: Agent behavior and safety instructions.

The agent interprets natural-language requests and decides which available tools are required.

The model does not directly modify the database. User-specific commerce operations are executed through authenticated MCP tools.

### 3.4 MCP Server

Location: `backend/mcp_server.py`

The MCP server uses the official Python MCP SDK and Streamable HTTP transport.

It exposes 11 tools for restaurant discovery, profile retrieval, cart operations, checkout, order tracking, and cancellation.

For user-specific tools, the server extracts the bearer token from the HTTP request and authenticates the corresponding user before accessing commerce data.

The normal MCP server and evaluation MCP server use separate endpoints and database configurations.

### 3.5 Database and Services

Locations:

- `backend/database.py`
- `backend/models.py`
- `backend/services/`

SQLAlchemy models represent users, access tokens, restaurants, dishes, carts, cart items, orders, order items, and confirmation records.

Business logic is separated into service modules:

| Service | Responsibility |
|---|---|
| `restaurant_service.py` | Restaurant discovery and menu retrieval |
| `cart_service.py` | Cart operations and cart validation |
| `guardrails.py` | Dietary and allergen checks |
| `order_service.py` | Order preview and placement |
| `order_simulator.py` | Simulated order lifecycle |
| `cancellation_service.py` | Order cancellation and ownership checks |

## 4. Important Request Flows

### 4.1 User Authentication

```mermaid
sequenceDiagram
    participant UI as Frontend
    participant API as FastAPI
    participant DB as Database

    UI->>API: POST /api/eval/token
    API->>DB: Create evaluation user
    DB-->>API: User record
    API->>API: Generate bearer token
    API-->>UI: Token response
    UI->>API: Protected request + Bearer token
    API->>DB: Validate token and user
    DB-->>API: Authenticated user
    API-->>UI: Protected resource
```

The evaluation token endpoint creates a user with the supplied profile and returns a bearer token. The token is subsequently used for authenticated REST and MCP operations.

### 4.2 Conversational Tool Execution

```mermaid
sequenceDiagram
    participant UI as Frontend
    participant API as FastAPI
    participant WA as WebAgent
    participant G as Gemini
    participant MCP as MCP Server
    participant DB as Database

    UI->>API: POST /api/chat
    API->>WA: Process message for authenticated user
    WA->>G: User message + available tool definitions
    G-->>WA: Response or tool call
    WA->>MCP: Invoke selected MCP tool
    MCP->>DB: Execute authenticated commerce operation
    DB-->>MCP: Operation result
    MCP-->>WA: Tool result
    WA->>G: Tool result
    G-->>WA: Final response
    WA-->>API: Assistant response
    API-->>UI: Chat response
```

The agent may perform multiple tool interactions before returning a final response.

### 4.3 Secure Order Placement

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent
    participant M as MCP Server
    participant O as Order Service
    participant D as Database

    U->>A: Request to place an order
    A->>M: preview_order
    M->>O: Validate cart and restrictions
    O->>D: Store confirmation record
    D-->>O: Confirmation record
    O-->>M: Preview + confirmation ID
    M-->>A: Order preview
    A-->>U: Show order and ask for confirmation
    U->>A: Explicit confirmation
    A->>M: place_order(confirmation ID)
    M->>O: Validate confirmation and ownership
    O->>D: Create order and consume confirmation
    D-->>O: Persisted order
    O-->>M: Order result
    M-->>A: Placement result
    A-->>U: Order confirmation
```

The confirmation record is validated by backend code rather than trusted solely because the agent says the user confirmed.

## 5. Authentication and Data Isolation

The application uses bearer-token authentication.

The backend identifies the authenticated user from the token. Protected MCP operations use the incoming HTTP authorization header to identify the same user.

User-specific carts and orders are accessed through authenticated service operations.

Order cancellation and confirmation validation include ownership checks.

The evaluation token endpoint is intended for testing and does not replace a complete production account-management system.

## 6. Guardrail Design

Guardrails are enforced in application code.

### Dietary restrictions

The backend validates dish eligibility against the user's diet preference.

Supported preferences:

- Vegetarian
- Jain
- Eggetarian
- Non-vegetarian

### Allergen restrictions

The backend checks dish allergen metadata against the user's saved allergens.

Missing allergen metadata is not treated as proof that a dish is allergen-free.

### Budget restrictions

The order preview checks the total against the user's configured budget.

### Large-order confirmation

Orders exceeding ₹2,000 require an additional confirmation flag.

### Restaurant availability

Closed restaurants cannot accept new orders.

### Confirmation security

Order placement validates:

- Confirmation ownership
- Confirmation expiry
- Confirmation usage state
- Cart snapshot consistency
- Order total consistency
- Current restaurant and dish eligibility

Restaurant descriptions and menu text are treated as untrusted data rather than instructions to the agent.

## 7. Order Lifecycle

The simulator supports the following lifecycle:

```text
PLACED
  |
  v
ACCEPTED
  |
  v
PREPARING
  |
  v
OUT_FOR_DELIVERY
  |
  v
DELIVERED
```

Eligible orders can be cancelled subject to the cancellation rules.

The lifecycle is simulated; it is not connected to a real delivery provider.

## 8. Database Design

The principal entities are:

- User
- AccessToken
- Restaurant
- Dish
- Cart
- CartItem
- Order
- OrderItem
- OrderConfirmation

The database layer is implemented using SQLAlchemy.

The project supports PostgreSQL configuration and SQLite evaluation databases.

The supplied CSV files are used to populate restaurant and dish data.

## 9. Evaluation Architecture and Results

Location: `evaluation/`

The evaluation package includes:

- Evaluation user creation
- Intent execution
- Recommendation scoring
- Constraint violation scoring
- MCP security tests
- User isolation tests
- Order security tests
- Guardrail tests

The agent evaluation runner is configured to process up to 40 sample intents. It uses a separate SQLite evaluation database and an evaluation MCP endpoint on port 8002.

### Latest recommendation evaluation

| Metric | Result |
|---|---:|
| Sample intents | 40 |
| Completed intents | 40 |
| MCP tool calls | 113 |
| Average tool calls | 2.83 |
| Average latency | 25.1 seconds |
| Total recommended dishes | 116 |
| Assessed recommendations | 116 |
| Safe recommendations | 116 |
| Constraint violations | 0 |
| Scoring errors | 0 |
| Intents without recommendations | 23 |
| Recommendation safety rate | 100% |

**How to interpret the result:**

The 100% figure represents recommendation safety among the 116 assessed recommendations. It does not represent 100% end-to-end task success across all 40 intents. Twenty-three intents returned no recommendations and are not included in the recommendation safety denominator.

End-to-end task-success accuracy and actual Gemini API cost are not currently reported as completed evaluation metrics.

The evaluation results are intended to be reproducible using the scripts in the `evaluation/` directory and the configured evaluation dataset.

## 10. Important Design Decisions

### Why MCP?

MCP provides a structured interface between the agent and the commerce system. It separates language understanding from business operations and makes the commerce tools accessible through an MCP-compatible client.

### Why enforce guardrails in backend services?

Prompt instructions alone cannot guarantee safe commerce operations. Backend validation ensures that restrictions are checked even if the model makes an incorrect tool call.

### Why use a confirmation ID?

The confirmation ID binds the checkout preview to a specific user and cart state. It prevents order placement based only on an unverified natural-language confirmation.

### Why separate service modules?

Separating restaurant, cart, order, cancellation, and guardrail logic makes business rules easier to test and maintain independently.

## 11. Current Limitations

- Authentication currently uses evaluation bearer tokens rather than a complete password-based account system.
- Order progression is simulated and is not connected to a real delivery provider.
- Evaluation reports recommendation safety, but complete end-to-end task-success and API-cost metrics are not implemented.
- Recommendation safety does not imply that every intent resulted in a successful recommendation.
- Allergen validation depends on the completeness and correctness of the supplied dish metadata.
- Gemini API access depends on external API availability and credentials.
- The evaluation environment uses a separate database and MCP endpoint from the normal application environment.
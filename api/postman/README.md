# Postman – VN Stock Evaluator API

This folder contains a Postman collection and environment that cover all API endpoints.

## Import

1. Open Postman.
2. **Collection**: Import → Upload Files → select `VN_Stock_Evaluator_API.postman_collection.json`.
3. **Environment**: Import → Upload Files → select `VN_Stock_Evaluator_API.postman_environment.json`.
4. In the top-right environment dropdown, choose **VN Stock Evaluator - Local**.

## Endpoints covered

| Folder    | Request              | Method | Path / description |
|-----------|----------------------|--------|--------------------|
| System    | Health check         | GET    | `/health` |
| Market    | Index overview       | GET    | `/api/index` |
| Market    | Foreign flow         | GET    | `/api/foreign-flow` |
| Ticker    | OHLCV                | GET    | `/api/ohlcv/{{ticker}}?days=365` |
| Ticker    | Fundamentals         | GET    | `/api/fundamentals/{{ticker}}` |
| Ticker    | News                 | GET    | `/api/news/{{ticker}}?days=7` |
| Ticker    | Earnings calendar    | GET    | `/api/earnings/{{ticker}}` |
| Workflow  | Workflow (no ticker)  | GET    | `/api/workflow` |
| Workflow  | Workflow (with ticker)| GET    | `/api/workflow?ticker=...&ohlcv_days=90&news_days=7` |

## Variables

- **base_url**: `http://127.0.0.1:8000` (change if your server runs elsewhere).
- **ticker**: `VCB` (used in Ticker and Workflow requests; change as needed).

Start the API with `uvicorn api.app.main:app --reload` from the project root before sending requests.

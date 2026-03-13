API backend for `vn_stock_evaluator`
====================================

This folder contains a FastAPI backend that exposes the core functionality of the `vn_stock_evaluator` library over HTTP.

## Running locally

1. Create and activate a virtual environment (recommended).
2. Install backend dependencies:

```bash
pip install -r api/requirements.txt
```

3. Start the development server from the project root:

```bash
uvicorn api.app.main:app --reload
```

The API will be available at `http://127.0.0.1:8000`. Interactive docs are at `http://127.0.0.1:8000/docs`.

## Postman

A Postman collection and environment that cover all endpoints are in `api/postman/`. Import the collection and environment, select **VN Stock Evaluator - Local**, then run any request. See `api/postman/README.md` for the endpoint list and variables.

## Notes

- This backend only adds new files under the `api/` directory and does **not** modify the existing `vn_stock_evaluator` package.
- The service imports and uses the existing data fetchers from `vn_stock_evaluator`, so any improvements there will automatically be reflected in the API responses.

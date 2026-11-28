# API contract

## GET /api/health

Reports process liveness. A successful response means FastAPI can serve requests. This call requires no authentication, query parameters, or request body.

**Status** `200 OK`  
**Content type** `application/json`

```json
{
  "status": "ok",
  "service": "modelshift-api"
}
```

Both fields are required and have the literal values shown above. The browser displays an unavailable state for a network error, timeout, non-success status, or unexpected response.

FastAPI publishes the schema at `GET /openapi.json` and interactive docs at `GET /docs`. The liveness handler has no database, Flagsmith, or inference dependency.

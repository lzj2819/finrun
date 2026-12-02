"""Run a single trusted data-service process; never multiple workers per instance."""

import uvicorn

if __name__ == "__main__":
    uvicorn.run("finrun_data.app:create_app", factory=True, host="0.0.0.0", port=8090,
                workers=1, access_log=False, log_level="warning", limit_concurrency=32,
                timeout_keep_alive=5, timeout_graceful_shutdown=5)

"""One error shape for every endpoint: {code, message, detail, job_id?} (plan section 6)."""
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, detail=None, job_id: str | None = None):
        self.status, self.code, self.message, self.detail, self.job_id = status, code, message, detail, job_id


def not_found(what: str, ident: str) -> ApiError:
    return ApiError(404, "not_found", f"{what} {ident} not found")


def install(app) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_req: Request, exc: ApiError):
        body = {"code": exc.code, "message": exc.message, "detail": exc.detail}
        if exc.job_id:
            body["job_id"] = exc.job_id
        return JSONResponse(status_code=exc.status, content=body)

    @app.exception_handler(RequestValidationError)
    async def _validation(_req: Request, exc: RequestValidationError):
        errs = exc.errors()
        msg = "; ".join(f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in errs[:3])
        return JSONResponse(status_code=422, content={"code": "invalid_request", "message": msg,
                                                      "detail": [dict(loc=e["loc"], msg=e["msg"]) for e in errs]})

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from app.routers.v1 import auth, benefits, call_outs, chats, devices, employee, incidents, pay, reports, schedules, shifts, swaps, sites, team
from app.admin_panel import mount_admin_panel

import asyncio

from app.services.clock_watch import watch_forever
from app.services.sms_service import send_activation_sms


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Surveille les clock out oubliés tant que l'API tourne (CLOCK_WATCH=off pour la couper)
    task = None if os.environ.get("CLOCK_WATCH", "on") == "off" else asyncio.create_task(watch_forever())
    yield
    if task:
        task.cancel()

# from fastapi.exceptions import RequestValidationError
# from starlette.exceptions import HTTPException as StarletteHTTPException
app = FastAPI(lifespan=lifespan)
app.include_router(auth.router, prefix="/api/v1", tags=["auth"])
app.include_router(employee.router, prefix="/api/v1", tags=["employee"])
app.include_router(sites.router, prefix="/api/v1", tags=["sites"])
app.include_router(schedules.router, prefix="/api/v1", tags=["schedules"])
app.include_router(shifts.router, prefix="/api/v1", tags=["shifts"])
app.include_router(swaps.router, prefix="/api/v1", tags=["swaps"])
app.include_router(call_outs.router, prefix="/api/v1", tags=["call-outs"])
app.include_router(chats.router, prefix="/api/v1", tags=["chats"])
app.include_router(devices.router, prefix="/api/v1", tags=["devices"])
app.include_router(incidents.router, prefix="/api/v1", tags=["incidents"])
app.include_router(reports.router, prefix="/api/v1", tags=["reports"])
app.include_router(benefits.router, prefix="/api/v1", tags=["benefits"])
app.include_router(pay.router, prefix="/api/v1", tags=["pay"])
app.include_router(team.router, prefix="/api/v1", tags=["team"])
mount_admin_panel(app)




# # ── Global exception handlers ────────────────────────────
# @app.exception_handler(StarletteHTTPException)
# async def http_exception_handler(request, exc: StarletteHTTPException):
#     return JSONResponse(
#         status_code=exc.status_code,
#         content={"detail": exc.detail},
#     )


# @app.exception_handler(RequestValidationError)
# async def validation_exception_handler(request, exc: RequestValidationError):
#     errors = []
#     for error in exc.errors():
#         errors.append({
#             "field":   " → ".join(str(loc) for loc in error.get("loc", [])),
#             "message": error.get("msg", "Validation error"),
#         })
#     return JSONResponse(
#         status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
#         content={"detail": errors},
#     )

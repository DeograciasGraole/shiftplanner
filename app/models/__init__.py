# Toutes les tables, importées ensemble pour que les relations entre elles se résolvent
from app.models import (  # noqa: F401
    user,
    refresh_token,
    password_reset_code,
    sites,
    resident,
    userSites,
    schedules,
    schedule_history,
    shifts,
    shift_swaps,
    call_outs,
    chat,
    devices_tokens,
    incidentNotes,
    incidents,
    reports,
)

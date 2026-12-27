"""Roles and permissions (RBAC).

Every API route names the permission it needs; nothing is decided by checking a role name inside a handler.
Least privilege: ``viewer`` can read results but never sees contact details, uploads, exports or erases anything.
"""

from __future__ import annotations

from enum import StrEnum


class Permission(StrEnum):
    JOBS_READ = "jobs:read"
    JOBS_WRITE = "jobs:write"
    CANDIDATES_READ = "candidates:read"
    CANDIDATES_UPLOAD = "candidates:upload"
    CANDIDATES_CONTACT = "candidates:contact"  # see e-mail / phone, include them in exports
    CANDIDATES_ERASE = "candidates:erase"
    MATCHING_RUN = "matching:run"
    RANKINGS_READ = "rankings:read"
    RANKINGS_EXPORT = "rankings:export"
    ANALYTICS_READ = "analytics:read"
    AGENTS_RUN = "agents:run"
    AGENTS_READ = "agents:read"
    REPORTS_READ = "reports:read"
    ADMIN_USERS = "admin:users"
    ADMIN_AUDIT = "admin:audit"
    ADMIN_RETENTION = "admin:retention"


class Role(StrEnum):
    ADMIN = "admin"
    RECRUITER = "recruiter"
    VIEWER = "viewer"


_P = Permission
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ADMIN: frozenset(Permission),
    Role.RECRUITER: frozenset(
        {
            _P.JOBS_READ,
            _P.JOBS_WRITE,
            _P.CANDIDATES_READ,
            _P.CANDIDATES_UPLOAD,
            _P.CANDIDATES_CONTACT,
            _P.MATCHING_RUN,
            _P.RANKINGS_READ,
            _P.RANKINGS_EXPORT,
            _P.ANALYTICS_READ,
            _P.AGENTS_RUN,
            _P.AGENTS_READ,
            _P.REPORTS_READ,
        }
    ),
    Role.VIEWER: frozenset(
        {
            _P.JOBS_READ,
            _P.CANDIDATES_READ,
            _P.RANKINGS_READ,
            _P.ANALYTICS_READ,
            _P.AGENTS_READ,
            _P.REPORTS_READ,
        }
    ),
}

ROLE_DESCRIPTIONS = {
    Role.ADMIN: "Full access, including user management, audit log, retention and erasure.",
    Role.RECRUITER: "Manage jobs, upload and review candidates, run matching and agents, export.",
    Role.VIEWER: "Read-only access to jobs and results; no contact details, uploads or exports.",
}


def permissions_for(role: str) -> frozenset[Permission]:
    try:
        return ROLE_PERMISSIONS[Role(role)]
    except ValueError:
        return frozenset()  # an unknown role has no access

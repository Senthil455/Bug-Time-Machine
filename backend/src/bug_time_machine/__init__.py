"""Bug Time Machine — distribution scaffold for the backend package.

The application itself lives in ``app/`` and is started with
``uvicorn app.main:app``. This module only exists so the build backend
(``uv_build``) can package the project.
"""

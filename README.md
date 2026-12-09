# CodeAtlas

A COBOL-first AI coding assistant for CODERED ’26, Unisys PS-02.
Built by Beyond Binary.

## Prototype workflow

Load a COBOL program and COPYBOOK, explore the code with cited evidence,
request a code change, review the diff, generate a test fixture, and inspect
the available validation results.

## Repository layout

- `frontend/` — React web workbench
- `backend/` — FastAPI API, parser integration, retrieval, and AI routes
- `sample-cobol/` — shared COBOL program and COPYBOOK fixtures
- `tests/` — parser, patch, and validation checks
- `docs/` — API contract and team notes

## Setup

Run instructions will be added when the frontend and backend starter apps are in place.

## Scope

The prototype supports a useful COBOL subset. Unsupported syntax, unresolved
COPYBOOKs, and unavailable compiler or test tools must be reported clearly.
Fortran is an extension path, not a language implemented in this prototype.

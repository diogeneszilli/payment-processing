# SFR3 Payment Processing System

Production-ready payment processing system for SFR3's portfolio of 10,500+ single-family rental homes across 20 states. Handles monthly rent collection, payment failures with retry/fallback, late fees, partial payments, refunds, payment plans, and double-entry accounting.

---

## Part 1: System Design & Architecture

#### Architecture Diagram

![Architecture Diagram](documentation/architecture-diagram.png)

#### Technical Design Document

**[documentation/technical-design.md](documentation/technical-design.md)**

---

## Part 2: Coding Exercise — Payment Processing MVP

#### Working Solution

**[project](project)**

#### Design Decisions & Trade-offs

**[project/DOCUMENTATION.md](project/DOCUMENTATION.md)**

### Quick Start

```bash
cd project
make init
```

- **API (Swagger):** http://localhost:8000/docs
- **Frontend Dashboard:** http://localhost:3000
- **Health Check:** http://localhost:8000/health

See **[project/README.md](project/README.md)** for all commands, tests, environment setup, and demo walkthrough.

---

## Repository Structure

```
├── documentation/
│   ├── technical-design.md            ← Part 1
│   ├── architecture-diagram.png
└── project/                           ← Part 2 (see project/README.md)
```

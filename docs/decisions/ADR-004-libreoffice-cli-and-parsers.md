# ADR-004: LibreOffice CLI First & Tiered Parsers

- **Status:** Accepted (Slice S0/S1)
- **Context:** Phase 0 environment audit confirmed LibreOffice `26.8.3.1` (`soffice`) works via headless CLI, whereas `python3-uno` is not installed.
- **Decision:** Use `soffice --headless --convert-to` with an isolated `-env:UserInstallation` profile and explicit timeout for rendering/validation. Use lightweight Tier-1 parsers (`python-docx`, `pypdf`, `openpyxl`, `python-pptx`) first, keeping Docling/MinerU as optional Tier-2/3 escalation.

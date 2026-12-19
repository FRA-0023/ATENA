"""Entry point for running structural and Decision Ledger audits over the Vault."""

from __future__ import annotations

from atena.config import load_config
from atena.services.linter_service import LinterService


def main() -> None:
    config = load_config()
    vault_dir = config["vault_dir"]

    linter = LinterService(vault_dir=vault_dir)
    report = linter.run_audit()
    report_path = linter.save_report(report)

    print(f"Vault audit complete ({report.total_notes_scanned} notes). Report saved to: {report_path}")


if __name__ == "__main__":
    main()

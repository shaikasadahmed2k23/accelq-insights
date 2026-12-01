from scripts.export_openapi import DEFAULT_OUT, render


def test_frontend_contract_is_up_to_date() -> None:
    """frontend-contract/openapi.json must match the code. Fix: python -m scripts.export_openapi"""
    assert DEFAULT_OUT.exists(), f"{DEFAULT_OUT} missing"
    assert DEFAULT_OUT.read_text(encoding="utf-8") == render()

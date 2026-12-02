from app import tools


def test_known_transaction_is_found():
    result = tools.execute("get_transaction_status", {"transaction_id": "TXN1001"})
    assert result["found"] is True
    assert result["status"] == "FAILED"


def test_unknown_transaction_is_not_found():
    result = tools.execute("get_transaction_status", {"transaction_id": "TXN9999"})
    assert result == {"found": False, "transaction_id": "TXN9999"}


def test_invalid_arguments_return_error_instead_of_raising():
    result = tools.execute("get_transaction_status", {"transaction_id": "DROP TABLE"})
    assert result["error"] == "invalid arguments"


def test_unknown_tool_returns_error():
    assert "error" in tools.execute("delete_account", {})


def test_recent_transactions_filtered_by_customer():
    result = tools.execute("get_recent_transactions", {"customer_id": "CUST2"})
    ids = [t["transaction_id"] for t in result["transactions"]]
    assert ids == ["TXN1003", "TXN1004"]


def test_refund_policy_rejects_unknown_topic():
    assert "error" in tools.execute("get_refund_policy", {"topic": "anything"})

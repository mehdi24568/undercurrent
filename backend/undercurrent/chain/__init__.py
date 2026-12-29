"""Read-only observation of public ledgers.

What this package can do: read public contract state from an Ethereum node, at one finalized block, when a user asks.
What it cannot do, by construction: sign, send, trade, hold keys or custody anything. The client refuses every JSON-RPC
method except the four read methods listed in ``rpc.ALLOWED_METHODS``.
"""

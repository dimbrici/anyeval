# inventory

Tiny stock-keeping CLI.

    python -m inventory --db stock.json list [--tag TAG]
    python -m inventory --db stock.json show SKU
    python -m inventory --db stock.json add SKU NAME QTY PRICE [--tag TAG ...]

Exit codes: 0 ok, 1 not found / runtime error, 2 usage error.

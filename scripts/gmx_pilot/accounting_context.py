"""The existing ledger's arithmetic, independent of diagnostic/caller settings."""
from decimal import Context, DivisionByZero, InvalidOperation, Overflow, ROUND_HALF_EVEN, localcontext
from functools import wraps


# Match the completed pilot's 60-digit Decimal arithmetic and default rounding,
# exponent range and traps. Copy this context for each operation; neither flags
# nor settings from the calling code enter the ledger or are changed by it.
_CONTEXT = Context(prec=60, rounding=ROUND_HALF_EVEN, Emin=-999999, Emax=999999,
                   capitals=1, clamp=0, flags=[],
                   traps=[InvalidOperation, DivisionByZero, Overflow])


def accounting_context(function):
    @wraps(function)
    def scoped(*args, **kwargs):
        with localcontext(_CONTEXT):
            return function(*args, **kwargs)
    return scoped

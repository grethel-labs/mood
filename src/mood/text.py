"""Text from callers and providers, made safe for one line of a log."""

_CONTROLS = dict.fromkeys((*range(0x20), *range(0x7F, 0xA0)), " ")


def one_line(text: str) -> str:
    """``text`` with line breaks and other control characters as spaces."""
    return text.replace("\n", " ").translate(_CONTROLS)

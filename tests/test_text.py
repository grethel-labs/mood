from mood.oidc import OidcClient
from mood.text import one_line


def test_control_characters_become_spaces() -> None:
    assert one_line("a\nb\r\nc\x1b[31md\x7f") == "a b  c [31md "


def test_a_name_from_the_provider_is_one_line() -> None:
    assert OidcClient.display_name({"preferred_username": "eve\nperson admin signed in"}) == (
        "eve person admin signed in"
    )

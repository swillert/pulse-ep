"""The password read from a pipe does not keep the line ending."""

import io

import pytest

from pulse_ep.cli.create_user import read_password_line


@pytest.mark.parametrize("ending", ["\n", "\r\n", ""])
def test_line_ending_is_not_part_of_the_password(ending):
    assert read_password_line(io.StringIO("s3cret word" + ending)) == "s3cret word"


def test_only_the_first_line_is_read():
    assert read_password_line(io.StringIO("first\r\nsecond\r\n")) == "first"

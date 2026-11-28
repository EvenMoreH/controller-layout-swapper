import os
from collections.abc import Iterator

import pytest

from controller_layout_swapper.app import WindowMeasure
from controller_layout_swapper.tui import TerminalMeter, read_cell_answer
from controller_layout_swapper.windows import CellSize


class Window:
    def getmaxyx(self) -> tuple[int, int]:
        return 27, 93


@pytest.fixture
def pipe() -> Iterator[tuple[int, int]]:
    read_end, write_end = os.pipe()
    yield read_end, write_end
    os.close(read_end)
    os.close(write_end)


class TestReadCellAnswer:
    def test_reads_until_the_answer(self, pipe: tuple[int, int]) -> None:
        read_end, write_end = pipe
        os.write(write_end, b"q\x1b[6;23;10t")
        assert read_cell_answer(read_end, 1.0) == b"q\x1b[6;23;10t"

    def test_a_zero_answer_ends_the_reading_too(self, pipe: tuple[int, int]) -> None:
        read_end, write_end = pipe
        os.write(write_end, b"\x1b[6;0;0t")
        assert read_cell_answer(read_end, 1.0) == b"\x1b[6;0;0t"

    def test_without_an_answer_the_bytes_read_until_the_timeout(
        self, pipe: tuple[int, int]
    ) -> None:
        read_end, write_end = pipe
        os.write(write_end, b"\x1b[6;23")
        times = iter([0.0, 0.0, 0.1, 0.3])
        assert read_cell_answer(read_end, 0.2, lambda: next(times)) == b"\x1b[6;23"

    def test_the_end_of_input(self) -> None:
        read_end, write_end = os.pipe()
        os.write(write_end, b"ab")
        os.close(write_end)
        try:
            assert read_cell_answer(read_end, 1.0) == b"ab"
        finally:
            os.close(read_end)


class TestTerminalMeter:
    def test_measures_the_size_and_the_cell(self, pipe: tuple[int, int]) -> None:
        answer_read, answer_write = pipe
        query_read, query_write = os.pipe()
        pushed: list[int] = []
        try:
            os.write(answer_write, b"a\x1b[6;23;10tb\xc5\x82")
            meter = TerminalMeter(Window(), answer_read, query_write, pushed.append, 0.5)
            assert meter.measure() == WindowMeasure(93, 27, CellSize(23, 10))
            assert os.read(query_read, 100) == b"\x1b[16t"
        finally:
            os.close(query_read)
            os.close(query_write)
        assert pushed == list(reversed(b"ab\xc5\x82"))

    def test_without_an_answer(self, pipe: tuple[int, int]) -> None:
        answer_read, _ = pipe
        query_read, query_write = os.pipe()
        try:
            pushed: list[int] = []
            meter = TerminalMeter(Window(), answer_read, query_write, pushed.append, 0.01)
            assert meter.measure() == WindowMeasure(93, 27, None)
            assert pushed == []
        finally:
            os.close(query_read)
            os.close(query_write)

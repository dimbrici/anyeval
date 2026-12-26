import sys

sys.path.insert(0, "/app")

from fizzbuzz import fizzbuzz


def test_fizzbuzz():
    assert [fizzbuzz(n) for n in (1, 3, 5, 15)] == ["1", "Fizz", "Buzz", "FizzBuzz"]

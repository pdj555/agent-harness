"""This process receives only pairs of current and goal tables on stdin."""
import json
import sys


def final_state(pair):
    current, goal = pair
    if not isinstance(current, dict) or not isinstance(goal, dict) or not goal:
        return None
    return current == goal


if __name__ == "__main__":
    print(json.dumps([final_state(pair) for pair in json.load(sys.stdin)]))

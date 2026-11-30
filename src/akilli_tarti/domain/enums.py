from enum import StrEnum


class Gender(StrEnum):
    MALE = "male"
    FEMALE = "female"


class GoalDirection(StrEnum):
    LOSE = "lose"
    GAIN = "gain"
    MAINTAIN = "maintain"

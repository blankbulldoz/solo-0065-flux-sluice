import re

from .errors import InputError

ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,31}\Z")
MAX_CAPACITY = 1_000_000


def fields(value, keys, label):
    if not isinstance(value, dict) or set(value) != set(keys.split()):
        raise InputError(f"{label}需要字段：{keys}")
    return value


def integer(value, minimum, maximum, label):
    if type(value) is not int or not minimum <= value <= maximum:
        raise InputError(f"{label}须为 {minimum} 至 {maximum} 的整数")
    return value


def identifier(value, label):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise InputError(f"{label}须为字母开头、至多 32 位的字母数字标识，可含横线和下划线")
    return value

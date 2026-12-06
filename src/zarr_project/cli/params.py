import argparse
import dataclasses
import typing
from argparse import ArgumentParser


def _unwrap(t):
    if typing.get_origin(t) is typing.Union:
        args = [a for a in typing.get_args(t) if a is not type(None)]
        return args[0] if len(args) == 1 else t
    return t

def _is_str_tuple(t) -> bool:
    t = _unwrap(t)
    return typing.get_origin(t) is tuple and typing.get_args(t)[:1] == (str,)

def add_params_arguments(parser: ArgumentParser, params_type):
    hints = typing.get_type_hints(params_type)
    group = parser.add_argument_group("parameters")
    for f in dataclasses.fields(params_type):
        flag = "--" + f.name.replace("_", "-")
        t = _unwrap(hints[f.name])
        if _is_str_tuple(t):
            group.add_argument(flag, nargs="+", default=None, metavar=f.name[:-1].upper())
        elif t is bool:
            group.add_argument(flag, action=argparse.BooleanOptionalAction, default=f.default)
        elif f.default == "":
            group.add_argument(flag, type=t, required=True)
        else:
            group.add_argument(flag, type=t, default=f.default, help=f"default: {f.default}")

def build_params(params_type, args):
    kw = {f.name: getattr(args, f.name) for f in dataclasses.fields(params_type)}
    return params_type(**kw)

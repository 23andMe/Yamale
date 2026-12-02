import re
from datetime import date, datetime
import ipaddress
from pprint import pformat
from .base import Validator
from . import constraints as con
from .. import util

# ABCs for containers were moved to their own module
try:
    from collections.abc import Sequence, Mapping
except ImportError:
    from collections import Sequence, Mapping


class String(Validator):
    """String validator"""

    tag = "str"
    constraints = [
        con.LengthMin,
        con.LengthMax,
        con.CharacterExclude,
        con.StringEquals,
        con.StringStartsWith,
        con.StringEndsWith,
        con.StringMatches,
    ]

    def _is_valid(self, value):
        return util.isstr(value)


class Number(Validator):
    """Number/float validator"""

    value_type = float
    tag = "num"
    constraints = [con.Min, con.Max]

    def _is_valid(self, value):
        return isinstance(value, (int, float)) and not isinstance(value, bool)


class Integer(Validator):
    """Integer validator"""

    value_type = int
    tag = "int"
    constraints = [con.Min, con.Max]

    def _is_valid(self, value):
        return isinstance(value, int) and not isinstance(value, bool)


class Boolean(Validator):
    """Boolean validator"""

    tag = "bool"

    def _is_valid(self, value):
        return isinstance(value, bool)


class Enum(Validator):
    """Enum validator"""

    tag = "enum"

    def __init__(self, *args, **kwargs):
        super(Enum, self).__init__(*args, **kwargs)
        self.enums = args

    def _is_valid(self, value):
        return value in self.enums

    def fail(self, value):
        return "'%s' not in %s" % (value, self.enums)


def _validators_from_args(args):
    validators = [val for val in args if isinstance(val, Validator)]
    # Bare validator names such as `num` parse to classes, not constants.
    literals = [val for val in args if not isinstance(val, (Validator, type))]
    if literals:
        validators.append(Enum(*literals))
    return validators


class Day(Validator):
    """Day validator. Format: YYYY-MM-DD"""

    value_type = date
    tag = "day"
    constraints = [con.Min, con.Max]

    def _is_valid(self, value):
        return isinstance(value, date)


class Timestamp(Validator):
    """Timestamp validator. Format: YYYY-MM-DD HH:MM:SS"""

    value_type = datetime
    tag = "timestamp"
    constraints = [con.Min, con.Max]

    def _is_valid(self, value):
        return isinstance(value, datetime)


class Map(Validator):
    """Map and dict validator"""

    tag = "map"
    constraints = [con.LengthMin, con.LengthMax, con.Key]

    def __init__(self, *args, **kwargs):
        super(Map, self).__init__(*args, **kwargs)
        self.validators = _validators_from_args(args)

    def _is_valid(self, value):
        return isinstance(value, Mapping)


class List(Validator):
    """List validator"""

    tag = "list"
    constraints = [con.LengthMin, con.LengthMax]

    def __init__(self, *args, **kwargs):
        super(List, self).__init__(*args, **kwargs)
        self.validators = _validators_from_args(args)

    def _is_valid(self, value):
        return isinstance(value, Sequence) and not util.isstr(value)


class Include(Validator):
    """Include validator"""

    tag = "include"

    def __init__(self, *args, **kwargs):
        self.include_name = args[0]
        self.strict = kwargs.pop("strict", None)
        super(Include, self).__init__(*args, **kwargs)

    def _is_valid(self, value):
        return True

    def get_name(self):
        return self.include_name


class Any(Validator):
    """Any of several types validator"""

    tag = "any"

    def __init__(self, *args, **kwargs):
        self.validators = _validators_from_args(args)
        super(Any, self).__init__(*args, **kwargs)

    def _is_valid(self, value):
        return True


class Subset(Validator):
    """Subset of several types validator"""

    tag = "subset"

    def __init__(self, *args, **kwargs):
        super(Subset, self).__init__(*args, **kwargs)
        self._allow_empty_set = bool(kwargs.pop("allow_empty", False))
        self.validators = _validators_from_args(args)
        if not self.validators:
            raise ValueError("'%s' requires at least one validator!" % self.tag)

    def _is_valid(self, value):
        return self.can_be_none or value is not None

    def fail(self, value):
        # Called in case `_is_valid` returns False
        return "'%s' may not be an empty set." % self.get_name()

    @property
    def is_optional(self):
        return self._allow_empty_set

    @property
    def can_be_none(self):
        return self._allow_empty_set


class Unique(Validator):
    """Rejects lists whose values repeat.

    ``unique()`` compares whole items; ``unique('key')`` compares each
    item's ``key`` value. Values only count as duplicates when their types
    match (``8080`` and ``"8080"`` differ). Mapping comparison is
    order-insensitive, so two equal mappings with different key order are
    duplicates. Additional validators apply to each item exactly like
    ``list()`` does, so item shapes can be composed with ``include()`` or
    any other validator. Items missing the configured key are checked but
    never compared.
    """

    tag = "unique"
    _missing = object()

    def __init__(self, *args, **kwargs):
        super(Unique, self).__init__(*args, **kwargs)
        args = list(args)
        self.key = None
        if args and isinstance(args[0], str):
            self.key = args.pop(0)
        self.validators = _validators_from_args(args)

    def _is_valid(self, value):
        return isinstance(value, (list, tuple))

    def fail(self, value):
        # Called in case `_is_valid` returns False
        return "'%s' is not a list." % (value,)

    def identity(self, item):
        """The value to compare for ``item``, or ``_missing`` when the item
        does not carry the configured key and is therefore skipped."""
        if self.key is None:
            return item
        if isinstance(item, dict) and self.key in item:
            return item[self.key]
        return self._missing

    @staticmethod
    def marker(identity):
        """Hashable, type-aware comparison marker for ``identity``. Unhashable
        values fall back to an order-insensitive canonical form (pprint sorts
        mapping keys), so equal mappings with different key order match."""
        try:
            hash(identity)
        except TypeError:
            return pformat(identity, sort_dicts=True)
        return (type(identity), identity)


class Null(Validator):
    """Validates null"""

    value_type = None
    tag = "null"

    def _is_valid(self, value):
        return value is None


class Regex(Validator):
    """Regular expression validator"""

    tag = "regex"
    _regex_flags = {"ignore_case": re.I, "multiline": re.M, "dotall": re.S}

    def __init__(self, *args, **kwargs):
        self.regex_name = kwargs.pop("name", None)

        flags = 0
        for k, v in util.get_iter(self._regex_flags):
            flags |= v if kwargs.pop(k, False) else 0

        self.regexes = [re.compile(arg, flags) for arg in args if util.isstr(arg)]
        super(Regex, self).__init__(*args, **kwargs)

    def _is_valid(self, value):
        return util.isstr(value) and any(r.match(value) for r in self.regexes)

    def get_name(self):
        return self.regex_name or self.tag + " match"


class Ip(Validator):
    """IP address validator"""

    tag = "ip"
    constraints = [con.IpVersion]

    def _is_valid(self, value):
        return self.ip_address(value)

    def ip_address(self, value):
        try:
            ipaddress.ip_interface(util.to_unicode(value))
        except ValueError:
            return False
        return True


class Mac(Regex):
    """MAC address validator"""

    tag = "mac"

    def __init__(self, *args, **kwargs):
        super(Mac, self).__init__(*args, **kwargs)
        self.regexes = [
            re.compile(r"[0-9a-fA-F]{2}([-:]?)[0-9a-fA-F]{2}(\1[0-9a-fA-F]{2}){4}$"),
            re.compile(r"[0-9a-fA-F]{4}([-.:]?)[0-9a-fA-F]{4}(\1[0-9a-fA-F]{4})$"),
        ]


class SemVer(Regex):
    """Semantic Versioning (semver.org) validator"""

    tag = "semver"

    def __init__(self, *args, **kwargs):
        super(SemVer, self).__init__(*args, **kwargs)
        self.regexes = [
            # https://semver.org/#is-there-a-suggested-regular-expression-regex-to-check-a-semver-string
            re.compile(
                r"^(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)(?:-(?P<prerelease>(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?(?:\+(?P<buildmetadata>[0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
            ),
        ]


DefaultValidators = {}

for v in util.get_subclasses(Validator):
    # Allow validator nodes to contain either tags or actual name
    DefaultValidators[v.tag] = v
    DefaultValidators[v.__name__] = v

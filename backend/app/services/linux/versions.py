"""
Version comparison for Debian (dpkg) and RPM, used by the retention policy.
Ports of dpkg's `verrevcmp` and rpm's `rpmvercmp`.
"""
from functools import cmp_to_key
from typing import Optional, Tuple


# ---------------------------------------------------------------- Debian ----

def _deb_order(c: str) -> int:
    if c.isdigit():
        return 0
    if c.isascii() and c.isalpha():
        return ord(c)
    if c == "~":
        return -1
    return ord(c) + 256


def _verrevcmp(a: str, b: str) -> int:
    i = j = 0
    la, lb = len(a), len(b)
    while i < la or j < lb:
        first_diff = 0
        while (i < la and not a[i].isdigit()) or (j < lb and not b[j].isdigit()):
            ac = _deb_order(a[i]) if i < la else 0
            bc = _deb_order(b[j]) if j < lb else 0
            if ac != bc:
                return ac - bc
            i += 1
            j += 1
        while i < la and a[i] == "0":
            i += 1
        while j < lb and b[j] == "0":
            j += 1
        while i < la and a[i].isdigit() and j < lb and b[j].isdigit():
            if not first_diff:
                first_diff = ord(a[i]) - ord(b[j])
            i += 1
            j += 1
        if i < la and a[i].isdigit():
            return 1
        if j < lb and b[j].isdigit():
            return -1
        if first_diff:
            return first_diff
    return 0


def split_deb_version(v: str) -> Tuple[int, str, str]:
    epoch = 0
    if ":" in v:
        e, v = v.split(":", 1)
        epoch = int(e) if e.isdigit() else 0
    if "-" in v:
        upstream, revision = v.rsplit("-", 1)
    else:
        upstream, revision = v, ""
    return epoch, upstream, revision


def compare_deb_versions(a: str, b: str) -> int:
    ea, ua, ra = split_deb_version(a)
    eb, ub, rb = split_deb_version(b)
    if ea != eb:
        return 1 if ea > eb else -1
    r = _verrevcmp(ua, ub)
    if r:
        return 1 if r > 0 else -1
    r = _verrevcmp(ra, rb)
    return 0 if r == 0 else (1 if r > 0 else -1)


# ------------------------------------------------------------------- RPM ----

def _isalnum(c: str) -> bool:
    return c.isascii() and c.isalnum()


def rpmvercmp(a: str, b: str) -> int:
    if a == b:
        return 0
    i = j = 0
    la, lb = len(a), len(b)
    while i < la or j < lb:
        while i < la and not _isalnum(a[i]) and a[i] not in "~^":
            i += 1
        while j < lb and not _isalnum(b[j]) and b[j] not in "~^":
            j += 1

        a_t = i < la and a[i] == "~"
        b_t = j < lb and b[j] == "~"
        if a_t or b_t:
            if not a_t:
                return 1
            if not b_t:
                return -1
            i += 1
            j += 1
            continue

        a_c = i < la and a[i] == "^"
        b_c = j < lb and b[j] == "^"
        if a_c or b_c:
            if i >= la:
                return -1
            if j >= lb:
                return 1
            if not a_c:
                return 1
            if not b_c:
                return -1
            i += 1
            j += 1
            continue

        if not (i < la and j < lb):
            break

        si, sj = i, j
        if a[i].isdigit():
            while i < la and a[i].isdigit():
                i += 1
            while j < lb and b[j].isdigit():
                j += 1
            isnum = True
        else:
            while i < la and a[i].isascii() and a[i].isalpha():
                i += 1
            while j < lb and b[j].isascii() and b[j].isalpha():
                j += 1
            isnum = False

        seg_a, seg_b = a[si:i], b[sj:j]
        if not seg_b:
            return 1 if isnum else -1
        if isnum:
            seg_a = seg_a.lstrip("0")
            seg_b = seg_b.lstrip("0")
            if len(seg_a) != len(seg_b):
                return 1 if len(seg_a) > len(seg_b) else -1
        if seg_a != seg_b:
            return 1 if seg_a > seg_b else -1

    if i >= la and j >= lb:
        return 0
    return -1 if i >= la else 1


def compare_rpm_evr(a: Tuple[Optional[str], str, Optional[str]], b: Tuple[Optional[str], str, Optional[str]]) -> int:
    ea = int(a[0] or 0)
    eb = int(b[0] or 0)
    if ea != eb:
        return 1 if ea > eb else -1
    r = rpmvercmp(a[1], b[1])
    if r:
        return r
    return rpmvercmp(a[2] or "", b[2] or "")


deb_version_key = cmp_to_key(compare_deb_versions)
rpm_evr_key = cmp_to_key(compare_rpm_evr)

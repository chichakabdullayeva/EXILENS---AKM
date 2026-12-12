"""Small DNS lookup helper for the attack-surface checks (public DNS, no zone transfers, no brute force)."""
import dns.exception
import dns.resolver

OK, NODATA, NXDOMAIN, ERROR = "ok", "nodata", "nxdomain", "error"


def lookup(name, rdtype, lifetime=4.0):
    """(status, answers): OK with answers as text, NODATA when the name exists without this record type,
    NXDOMAIN when the name does not exist, ERROR when DNS did not answer (timeouts, refused, offline)."""
    try:
        answer = dns.resolver.resolve(name.rstrip(".") + ".", rdtype, lifetime=lifetime, search=False)
    except dns.resolver.NXDOMAIN:
        return NXDOMAIN, []
    except dns.resolver.NoAnswer:
        return NODATA, []
    except (dns.exception.DNSException, OSError, ValueError):
        return ERROR, []
    if rdtype == "TXT":
        return OK, [b"".join(record.strings).decode("utf-8", "replace") for record in answer]
    return OK, [record.to_text().rstrip(".") for record in answer]

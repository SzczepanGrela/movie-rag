from ipaddress import ip_address

from starlette.requests import Request


def client_ip(request: Request, *, trusted_hops: int, production: bool = False) -> str:
    # Production is reachable only through the tunnel. If the edge address is
    # missing, share a peer bucket rather than trusting a visitor's XFF chain.
    peer = request.client.host if request.client else "unknown"
    addresses = request.headers.getlist("cf-connecting-ip")
    if addresses:
        if len(addresses) != 1 or "%" in addresses[0]:
            return peer
        try:
            return str(ip_address(addresses[0].strip()))
        except ValueError:
            return peer
    if production:
        return peer
    xff = request.headers.get("x-forwarded-for")
    if xff and trusted_hops > 0:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if len(parts) >= trusted_hops:
            return parts[-trusted_hops]
    return peer

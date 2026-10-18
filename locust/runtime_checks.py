"""Small HTTP correctness probe for the existing local Sylius demo fixtures."""

import argparse
import html
import json
import re
import uuid
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import requests


class Tags(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class Shop:
    def __init__(self, host):
        self.host = host
        self.session = requests.Session()
        self.session.headers["Host"] = "localhost"

    def request(self, method, path, **kwargs):
        for _ in range(8):
            response = self.session.request(
                method, self.host + path, timeout=20, allow_redirects=False, **kwargs
            )
            if response.status_code not in (301, 302, 303, 307, 308):
                return response
            target = urlparse(response.headers["Location"])
            assert target.hostname in (None, "localhost", urlparse(self.host).hostname), "Foreign redirect"
            path = target.path + ("?" + target.query if target.query else "")
            if response.status_code in (301, 302, 303):
                method, kwargs = "GET", {}
        raise AssertionError("Redirect loop")

    def get(self, path):
        response = self.request("GET", path)
        assert response.status_code == 200, f"GET {path}: HTTP {response.status_code}"
        return response

    def live(self, source, component, action="", updated=None, args=None):
        nodes = [a for _, a in Tags(source).tags if a.get("data-live-name-value") == component]
        assert nodes, f"Missing component {component}"
        node = nodes[0]
        payload = {"props": json.loads(node["data-live-props-value"]), "updated": updated or {}, "args": args or {}}
        if component == "sylius_shop:cart:form":
            # Match the browser's nested-component protocol during a rerender.
            payload["children"] = {
                attrs["id"]: {"fingerprint": attrs.get("data-live-fingerprint-value", ""), "tag": tag}
                for tag, attrs in Tags(source).tags
                if attrs.get("data-live-name-value") == "sylius_shop:cart:summary"
                and attrs.get("id")
            }
        path = node["data-live-url-value"] + ("/" + action if action else "")
        response = self.session.post(
            self.host + path, data={"data": json.dumps(payload)}, timeout=20,
            allow_redirects=False,
            headers={"Accept": "application/vnd.live-component+html", "X-Requested-With": "XMLHttpRequest", "X-Live-Url": "/en_US/cart/"},
        )
        assert response.status_code in (200, 204, 302, 303), f"{component}/{action}: HTTP {response.status_code}"
        return response

    def add(self, slug):
        response = self.get("/en_US/products/" + slug)
        self.live(response.text, "sylius_shop:product:add_to_cart_form", "addToCart")

    def cart(self):
        source = self.get("/en_US/cart/").text
        table = re.search(r'<table class="table align-middle"[\s\S]*?</table>', source)
        tags = Tags(table[0] if table else "").tags
        products = {urlparse(a["href"]).path.split("/")[-1] for tag, a in tags if tag == "a" and "/products/" in a.get("href", "")}
        quantities = [int(a["value"]) for tag, a in tags if tag == "input" and a.get("type") == "number"]
        return source, products, quantities

    def form(self, source, name, overrides=None):
        forms = re.findall(r"<form\b[^>]*>[\s\S]*?</form>", source)
        form = next((f for f in forms if f'name="{name}"' in f), None)
        assert form, f"Missing form {name}"
        tags = Tags(form).tags
        fields = {}
        for tag, attrs in tags:
            if tag != "input" or not attrs.get("name") or "disabled" in attrs:
                continue
            kind = attrs.get("type", "text")
            if kind in ("checkbox", "submit", "button"):
                continue
            if kind == "radio" and attrs["name"] in fields:
                continue
            fields[attrs["name"]] = attrs.get("value", "")
        fields.update(overrides or {})
        response = self.request("POST", tags[0][1].get("action", "/en_US/checkout/address"), data=fields)
        return response


def run(host):
    results = []
    metadata = {}

    def check(name, operation):
        try:
            operation()
            results.append({"case": name, "status": "PASS"})
        except Exception as exc:
            results.append({"case": name, "status": "FAIL", "reason": str(exc)})

    a, b = Shop(host), Shop(host)
    p1, p2 = "apollo-t-shirt", "beach-bonfire-beauty"

    def browse():
        a.get("/en_US/")
        page = a.get("/en_US/products/" + p1)
        assert "Apollo T-Shirt" in html.unescape(page.text)

    def cart_isolation():
        a.add(p1)
        a.add(p1)
        b.add(p2)
        for _ in range(3):
            assert a.cart()[1:] == ({p1}, [2]), "A cart products/quantity mismatch"
            assert b.cart()[1:] == ({p2}, [1]), "B cart products/quantity mismatch"

    def update_quantity():
        source = a.cart()[0]
        a.live(source, "sylius_shop:cart:form", updated={"sylius_shop_cart.items.0.quantity": "1"})
        assert a.cart()[1:] == ({p1}, [1]), "Cart quantity was not updated"

    def remove():
        a.live(a.cart()[0], "sylius_shop:cart:form", "removeItem", args={"index": 0})
        assert a.cart()[1:] == (set(), []), "Removed product remains in cart"
        assert b.cart()[1:] == ({p2}, [1]), "Updating A changed B"

    def address_validation():
        visitor = Shop(host)
        visitor.add(p1)
        page = visitor.get("/en_US/checkout/address")
        response = visitor.form(page.text, "sylius_shop_checkout_address")
        assert response.status_code in (200, 422), f"Invalid address: HTTP {response.status_code}"
        assert "/checkout/address" in response.url, "Invalid address advanced checkout"
        assert re.search(r"invalid-feedback|form-error|This value should not be blank", response.text), "No address validation error"
        assert b.cart()[1:] == ({p2}, [1]), "Validation affected B cart"

    def purchase():
        buyer = Shop(host)
        buyer.add(p1)
        email = f"codex-runtime-{uuid.uuid4().hex[:12]}@example.test"
        metadata["purchase_email"] = email
        prefix = "sylius_shop_checkout_address"
        fields = {f"{prefix}[customer][email]": email}
        for kind in ("billingAddress", "shippingAddress"):
            for key, value in {"firstName": "Runtime", "lastName": "Check", "street": "Test Street 1", "countryCode": "PL", "city": "Warsaw", "postcode": "00-001"}.items():
                fields[f"{prefix}[{kind}][{key}]"] = value
        response = buyer.form(buyer.get("/en_US/checkout/address").text, prefix, fields)
        assert "/checkout/select-shipping" in response.url, f"Address did not advance: {response.status_code} {response.url}"
        response = buyer.form(response.text, "sylius_shop_checkout_select_shipping")
        assert "/checkout/select-payment" in response.url, f"Shipping did not advance: {response.status_code} {response.url}"
        radios = [attrs for tag, attrs in Tags(response.text).tags if tag == "input" and attrs.get("type") == "radio"]
        offline = next((x for x in radios if x.get("value") in ("cash_on_delivery", "bank_transfer")), None)
        assert offline, "No known offline payment option; refusing external payment"
        response = buyer.form(response.text, "sylius_shop_checkout_select_payment", {offline["name"]: offline["value"]})
        assert "/checkout/complete" in response.url, f"Payment did not advance: {response.status_code} {response.url}"
        response = buyer.form(response.text, "sylius_checkout_complete")
        assert response.status_code == 200 and "/order/thank-you" in response.url, f"No order confirmation: {response.status_code} {response.url}"
        assert buyer.cart()[1:] == (set(), []), "Purchased cart remains active"
        assert b.cart()[1:] == ({p2}, [1]), "Purchase affected B cart"
        metadata["payment"] = offline["value"]

    for name, operation in (("browse", browse), ("guest_cart_isolation", cart_isolation), ("cart_quantity_update", update_quantity), ("cart_remove", remove), ("invalid_address", address_validation), ("offline_purchase", purchase)):
        check(name, operation)
    return {"host": host, "checks": results, **metadata}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.host.rstrip("/"))
    encoded = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(encoded + "\n")
    print(encoded)
    raise SystemExit(any(item["status"] == "FAIL" for item in result["checks"]))

import os
import html
import json
import random
import re
from urllib.parse import urlparse

from locust import HttpUser, between, task


REQUEST_TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "10"))
SHOP_HOST_HEADER = os.getenv("SHOP_HOST_HEADER", "localhost")
PRODUCT_PATHS = [
    path.strip()
    for path in os.getenv(
        "PRODUCT_PATHS",
        "/en_US/products/apollo-t-shirt,/en_US/products/beach-bonfire-beauty,/en_US/products/meteor-echo-t-shirt",
    ).split(",")
    if path.strip()
]


class SyliusShopUser(HttpUser):
    abstract = True
    wait_time = between(0.2, 1.0)

    @task(6)
    def shop_homepage(self):
        self._get("/en_US/", "shop home")

    @task(2)
    def root_redirect(self):
        self._get("/", "root redirect")

    @task(1)
    def admin_login(self):
        self._get("/admin/login", "admin login")

    @task(3)
    def product_cart_checkout_flow(self):
        product_path = random.choice(PRODUCT_PATHS)

        product_response = self._get(product_path, "product page")
        if not product_response or product_response.status_code >= 400:
            return

        if not self._add_to_cart(product_path, product_response.text):
            return

        cart_response = self._get("/en_US/cart/", "cart page")
        if not cart_response or cart_response.status_code >= 400:
            return

        self._checkout()
        self.client.cookies.clear()

    def _get(self, path, label):
        name = f"{self.server_name} {label}"
        headers = {"Host": SHOP_HOST_HEADER}
        with self.client.get(path, name=name, timeout=REQUEST_TIMEOUT_SECONDS, headers=headers, catch_response=True) as response:
            if response.status_code >= 500:
                response.failure(f"HTTP {response.status_code}")
            return response

    def _add_to_cart(self, product_path, product_html):
        component = re.search(
            r'data-live-name-value="sylius_shop:product:add_to_cart_form"[\s\S]*?'
            r'data-live-url-value="([^"]+)"[\s\S]*?'
            r'data-live-props-value="([^"]+)"',
            product_html,
        )
        name = f"{self.server_name} add to cart"

        if not component:
            self.environment.events.request.fire(
                request_type="POST",
                name=name,
                response_time=0,
                response_length=0,
                exception=RuntimeError("Missing add-to-cart component"),
                context={},
            )
            return False

        component_url = html.unescape(component.group(1))
        props = json.loads(html.unescape(component.group(2)))
        payload = {"props": props, "updated": {}, "args": {}}
        headers = {
            "Host": SHOP_HOST_HEADER,
            "Accept": "application/vnd.live-component+html",
            "X-Requested-With": "XMLHttpRequest",
            "X-Live-Url": product_path,
        }

        with self.client.post(
            f"{component_url}/addToCart",
            name=name,
            data={"data": json.dumps(payload)},
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
            catch_response=True,
        ) as response:
            if response.status_code not in (200, 204, 302, 303):
                response.failure(f"HTTP {response.status_code}")
                return False

            return True

    def _checkout(self):
        headers = {"Host": SHOP_HOST_HEADER}

        with self.client.get(
            "/en_US/checkout/",
            name=f"{self.server_name} checkout start",
            headers=headers,
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
            catch_response=True,
        ) as response:
            if response.status_code not in (200, 302, 303):
                response.failure(f"HTTP {response.status_code}")
                return

            location = response.headers.get("Location")

        if location:
            next_path = urlparse(location).path
            if next_path:
                self._get(next_path, "checkout address")


class NginxShopUser(SyliusShopUser):
    abstract = False
    host = os.getenv("NGINX_BASE_URL", "http://sylius-nginx")
    server_name = "nginx"


class ApacheShopUser(SyliusShopUser):
    abstract = False
    host = os.getenv("APACHE_BASE_URL", "http://sylius-apache")
    server_name = "apache"


class FrankenPhpShopUser(SyliusShopUser):
    abstract = False
    host = os.getenv("FRANKENPHP_BASE_URL", "http://sylius-frankenphp")
    server_name = "frankenphp"

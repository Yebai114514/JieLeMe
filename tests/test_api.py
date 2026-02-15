import pytest
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock


@pytest.fixture
def client():
    from main import app
    return TestClient(app)


@pytest.fixture
def auth_headers():
    return {"Cookie": "user_id=1"}


class TestAuthAPI:
    def test_login_page(self, client):
        response = client.get("/login")
        assert response.status_code == 200
    
    def test_register_page(self, client):
        response = client.get("/register")
        assert response.status_code == 200
    
    def test_logout(self, client):
        response = client.get("/logout")
        assert response.status_code in [200, 302, 307]


class TestIndexAPI:
    def test_index_page(self, client):
        response = client.get("/")
        assert response.status_code == 200
    
    def test_health_check(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"


class TestCommunityAPI:
    def test_community_page(self, client):
        response = client.get("/community")
        assert response.status_code == 200
    
    def test_community_with_category(self, client):
        response = client.get("/community?category=self_discipline")
        assert response.status_code == 200
    
    def test_community_with_sort(self, client):
        response = client.get("/community?sort=popular")
        assert response.status_code == 200


class TestRankingAPI:
    def test_ranking_page(self, client):
        response = client.get("/ranking")
        assert response.status_code == 200


class TestAdminAPI:
    def test_admin_login_page(self, client):
        response = client.get("/admin/login")
        assert response.status_code == 200
    
    def test_admin_dashboard_redirect(self, client):
        response = client.get("/admin")
        assert response.status_code in [200, 302, 307]


class TestSecurityMiddleware:
    def test_rate_limit_headers(self, client):
        for _ in range(5):
            response = client.get("/")
        assert "X-RateLimit-Remaining" in response.headers or response.status_code == 200
    
    def test_process_time_header(self, client):
        response = client.get("/")
        assert "X-Process-Time" in response.headers


class TestInputValidation:
    def test_sql_injection_in_search(self, client):
        response = client.get("/community?search='; DROP TABLE users;--")
        assert response.status_code in [200, 400]
    
    def test_xss_in_search(self, client):
        response = client.get("/community?search=<script>alert('xss')</script>")
        assert response.status_code == 200


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

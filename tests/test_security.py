import pytest
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.security import (
    sanitize_input, check_sql_injection, InputSanitizer,
    PasswordValidator, UsernameValidator, SecurityConfig
)


class TestInputSanitization:
    def test_sanitize_basic_html(self):
        assert sanitize_input("<script>alert('xss')</script>") != "<script>alert('xss')</script>"
    
    def test_sanitize_javascript_protocol(self):
        result = sanitize_input("javascript:alert('xss')")
        assert "javascript:" not in result.lower() or result != "javascript:alert('xss')"
    
    def test_sanitize_onclick(self):
        result = sanitize_input("<img onclick='alert(1)'>")
        assert "onclick" not in result.lower() or result != "<img onclick='alert(1)'>"
    
    def test_sanitize_normal_text(self):
        assert sanitize_input("Hello World") == "Hello World"
    
    def test_sanitize_chinese_text(self):
        assert sanitize_input("你好世界") == "你好世界"
    
    def test_sanitize_empty_string(self):
        assert sanitize_input("") == ""
    
    def test_sanitize_none(self):
        assert sanitize_input(None) is None


class TestSQLInjectionDetection:
    def test_detect_basic_injection(self):
        assert check_sql_injection("'; DROP TABLE users; --") == True
    
    def test_detect_union_select(self):
        assert check_sql_injection("1 UNION SELECT * FROM users") == True
    
    def test_detect_normal_query(self):
        assert check_sql_injection("SELECT * FROM products WHERE id = 1") == False
    
    def test_detect_normal_text(self):
        assert check_sql_injection("Hello World") == False
    
    def test_detect_sleep_injection(self):
        assert check_sql_injection("1; SLEEP(5)") == True
    
    def test_detect_empty_string(self):
        assert check_sql_injection("") == False


class TestInputSanitizer:
    def test_sanitize_username(self):
        result = InputSanitizer.sanitize_username("test@user!")
        assert "@" not in result
        assert "!" not in result
    
    def test_sanitize_username_chinese(self):
        result = InputSanitizer.sanitize_username("测试用户")
        assert result == "测试用户"
    
    def test_sanitize_username_length(self):
        long_name = "a" * 30
        result = InputSanitizer.sanitize_username(long_name)
        assert len(result) <= 20
    
    def test_sanitize_content(self):
        result = InputSanitizer.sanitize_content("<script>alert('xss')</script>")
        assert "<script>" not in result
    
    def test_sanitize_content_length(self):
        long_content = "a" * 15000
        result = InputSanitizer.sanitize_content(long_content)
        assert len(result) <= 10000
    
    def test_sanitize_title(self):
        result = InputSanitizer.sanitize_title("<h1>Title</h1>")
        assert "<h1>" not in result
    
    def test_sanitize_search(self):
        result = InputSanitizer.sanitize_search("test'; DROP TABLE users;--")
        assert "'" not in result
        assert ";" not in result


class TestPasswordValidator:
    def test_valid_password(self):
        result = PasswordValidator.validate("Test123!@#")
        assert result["valid"] == True
        assert len(result["errors"]) == 0
    
    def test_short_password(self):
        result = PasswordValidator.validate("abc")
        assert result["valid"] == False
        assert "密码长度至少6个字符" in result["errors"]
    
    def test_weak_password(self):
        result = PasswordValidator.validate("abcdef")
        assert result["strength"] <= 2
    
    def test_strong_password(self):
        result = PasswordValidator.validate("Test123!@#Good")
        assert result["strength"] >= 3
    
    def test_empty_password(self):
        result = PasswordValidator.validate("")
        assert result["valid"] == False
    
    def test_long_password(self):
        result = PasswordValidator.validate("a" * 150)
        assert result["valid"] == False


class TestUsernameValidator:
    def test_valid_username(self):
        result = UsernameValidator.validate("testuser")
        assert result["valid"] == True
    
    def test_valid_chinese_username(self):
        result = UsernameValidator.validate("测试用户")
        assert result["valid"] == True
    
    def test_short_username(self):
        result = UsernameValidator.validate("a")
        assert result["valid"] == False
        assert "用户名长度至少2个字符" in result["errors"]
    
    def test_long_username(self):
        result = UsernameValidator.validate("a" * 25)
        assert result["valid"] == False
        assert "用户名长度不能超过20个字符" in result["errors"]
    
    def test_forbidden_username(self):
        result = UsernameValidator.validate("admin")
        assert result["valid"] == False
        assert "该用户名不可使用" in result["errors"]
    
    def test_special_chars_username(self):
        result = UsernameValidator.validate("test@user")
        assert result["valid"] == False
        assert "用户名只能包含字母、数字、下划线和中文" in result["errors"]


class TestSecurityConfig:
    def test_csrf_enabled_default(self):
        assert SecurityConfig.CSRF_ENABLED == True
    
    def test_xss_filter_enabled_default(self):
        assert SecurityConfig.XSS_FILTER_ENABLED == True
    
    def test_security_headers_exist(self):
        headers = SecurityConfig.SECURITY_HEADERS
        assert "X-Content-Type-Options" in headers
        assert "X-Frame-Options" in headers
        assert "Content-Security-Policy" in headers


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

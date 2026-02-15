import pytest
import sys
import os
import tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestDatabaseOperations:
    @pytest.fixture(autouse=True)
    def setup_database(self):
        import sqlite3
        self.temp_db = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        self.db_path = self.temp_db.name
        self.temp_db.close()
        
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.cursor = self.conn.cursor()
        
        self._create_tables()
        
        yield
        
        self.conn.close()
        os.unlink(self.db_path)
    
    def _create_tables(self):
        self.cursor.execute('''
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                avatar TEXT DEFAULT '',
                bio TEXT DEFAULT '',
                level INTEGER DEFAULT 1,
                exp INTEGER DEFAULT 0,
                currency INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        self.cursor.execute('''
            CREATE TABLE records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                start_date DATE NOT NULL,
                last_checkin DATE,
                max_days INTEGER DEFAULT 0,
                current_days INTEGER DEFAULT 0,
                total_checkins INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        
        self.cursor.execute('''
            CREATE TABLE checkins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                checkin_date DATE NOT NULL,
                note TEXT,
                mood TEXT DEFAULT 'good',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id),
                UNIQUE(user_id, checkin_date)
            )
        ''')
        
        self.conn.commit()
    
    def test_create_user(self):
        self.cursor.execute(
            "INSERT INTO users (username, password, currency) VALUES (?, ?, ?)",
            ("testuser", "hashedpassword", 100)
        )
        self.conn.commit()
        
        self.cursor.execute("SELECT * FROM users WHERE username = ?", ("testuser",))
        user = self.cursor.fetchone()
        
        assert user is not None
        assert user["username"] == "testuser"
        assert user["currency"] == 100
    
    def test_unique_username(self):
        self.cursor.execute(
            "INSERT INTO users (username, password) VALUES (?, ?)",
            ("uniqueuser", "password")
        )
        self.conn.commit()
        
        with pytest.raises(Exception):
            self.cursor.execute(
                "INSERT INTO users (username, password) VALUES (?, ?)",
                ("uniqueuser", "password2")
            )
    
    def test_create_record(self):
        self.cursor.execute(
            "INSERT INTO users (username, password) VALUES (?, ?)",
            ("recorduser", "password")
        )
        user_id = self.cursor.lastrowid
        
        self.cursor.execute(
            "INSERT INTO records (user_id, start_date, current_days, max_days) VALUES (?, date('now'), 0, 0)",
            (user_id,)
        )
        self.conn.commit()
        
        self.cursor.execute("SELECT * FROM records WHERE user_id = ?", (user_id,))
        record = self.cursor.fetchone()
        
        assert record is not None
        assert record["user_id"] == user_id
    
    def test_checkin_unique_constraint(self):
        from datetime import datetime
        
        self.cursor.execute(
            "INSERT INTO users (username, password) VALUES (?, ?)",
            ("checkinuser", "password")
        )
        user_id = self.cursor.lastrowid
        
        today = datetime.now().strftime("%Y-%m-%d")
        
        self.cursor.execute(
            "INSERT INTO checkins (user_id, checkin_date, mood) VALUES (?, ?, 'good')",
            (user_id, today)
        )
        self.conn.commit()
        
        with pytest.raises(Exception):
            self.cursor.execute(
                "INSERT INTO checkins (user_id, checkin_date, mood) VALUES (?, ?, 'good')",
                (user_id, today)
            )
    
    def test_update_user_currency(self):
        self.cursor.execute(
            "INSERT INTO users (username, password, currency) VALUES (?, ?, ?)",
            ("currencyuser", "password", 100)
        )
        user_id = self.cursor.lastrowid
        
        self.cursor.execute(
            "UPDATE users SET currency = currency + 50 WHERE id = ?",
            (user_id,)
        )
        self.conn.commit()
        
        self.cursor.execute("SELECT currency FROM users WHERE id = ?", (user_id,))
        user = self.cursor.fetchone()
        
        assert user["currency"] == 150
    
    def test_delete_user_cascade(self):
        self.cursor.execute(
            "INSERT INTO users (username, password) VALUES (?, ?)",
            ("deleteuser", "password")
        )
        user_id = self.cursor.lastrowid
        
        self.cursor.execute(
            "INSERT INTO records (user_id, start_date) VALUES (?, date('now'))",
            (user_id,)
        )
        
        self.cursor.execute("DELETE FROM records WHERE user_id = ?", (user_id,))
        self.cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
        self.conn.commit()
        
        self.cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        assert self.cursor.fetchone() is None


class TestUserLevel:
    LEVELS = [
        (0, "炼气期"), (100, "筑基期"), (300, "金丹期"), (600, "元婴期"),
        (1000, "化神期"), (1500, "合体期"), (2100, "大乘期"), (3000, "渡劫期")
    ]
    
    def get_user_level(self, exp):
        for i, (required_exp, level_name) in enumerate(self.LEVELS):
            if exp < required_exp:
                return (i, self.LEVELS[i-1][1]) if i > 0 else (1, self.LEVELS[0][1])
        return (len(self.LEVELS), self.LEVELS[-1][1])
    
    def test_level_1(self):
        level, name = self.get_user_level(0)
        assert level == 1
        assert name == "炼气期"
    
    def test_level_2(self):
        level, name = self.get_user_level(100)
        assert level == 2
        assert name == "筑基期"
    
    def test_level_3(self):
        level, name = self.get_user_level(300)
        assert level == 3
        assert name == "金丹期"
    
    def test_level_between(self):
        level, name = self.get_user_level(150)
        assert level == 2
        assert name == "筑基期"
    
    def test_max_level(self):
        level, name = self.get_user_level(5000)
        assert level == 8
        assert name == "渡劫期"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

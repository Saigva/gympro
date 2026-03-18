import unittest
from app import app, db, User

class FlaskAppTests(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.client = app.test_client()
        with app.app_context():
            db.create_all()

    def test_login_page_loads(self):
        response = self.client.get('/login')
        self.assertEqual(response.status_code, 200)
        # Шукаємо поле вводу замість слова Login, бо сайт українською
        self.assertIn(b'name="username"', response.data)

    def test_unauthorized_access(self):
        response = self.client.get('/dashboard', follow_redirects=False)
        self.assertEqual(response.status_code, 302) # Перенаправлення на вхід

if __name__ == '__main__':
    unittest.main()
import asyncio
import os
import re
import sqlite3
import tempfile
import unittest

from fastapi import HTTPException

import database

fd, _bot_import_db_path = tempfile.mkstemp(suffix='.db')
os.close(fd)
database.DB_PATH = _bot_import_db_path
import bot
os.remove(_bot_import_db_path)


class PricingLogicTests(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        database.DB_PATH = self.db_path
        database.init_db()

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_buy_and_sell_prices_set_both_directions_without_percent(self):
        database.set_pair_price('GEL', 'RUB', 'sell', 30)
        database.set_pair_price('GEL', 'RUB', 'buy', 28)

        self.assertAlmostEqual(database.get_effective_rate('GEL', 'RUB'), 28)
        self.assertAlmostEqual(database.get_effective_rate('RUB', 'GEL'), 1 / 30)
        self.assertEqual(database.get_commission('GEL', 'RUB'), 0)
        self.assertEqual(database.get_commission('RUB', 'GEL'), 0)

    def test_yuan_is_supported_and_its_rates_are_editable_in_both_directions(self):
        self.assertIn('CNY', database.SUPPORTED_CURRENCIES)
        pairs = {
            (item['base_currency'], item['quote_currency'])
            for item in database.get_pair_prices()
        }
        self.assertTrue({
            ('CNY', 'RUB'),
            ('CNY', 'GEL'),
            ('USD', 'CNY'),
            ('USDT', 'CNY'),
            ('CNY', 'AMD'),
        }.issubset(pairs))

        database.set_pair_price('CNY', 'RUB', 'buy', 12)
        database.set_pair_price('CNY', 'RUB', 'sell', 13)
        self.assertAlmostEqual(database.get_effective_rate('CNY', 'RUB'), 12)
        self.assertAlmostEqual(database.get_effective_rate('RUB', 'CNY'), 1 / 13)

    def test_reverse_pair_can_be_edited_in_its_displayed_direction(self):
        database.set_pair_price('GEL', 'CNY', 'sell', 2.60)
        database.set_pair_price('GEL', 'CNY', 'buy', 2.57)

        pair = database.get_pair_price('GEL', 'CNY')
        self.assertAlmostEqual(pair['buy_rate'], 2.57)
        self.assertAlmostEqual(pair['sell_rate'], 2.60)
        self.assertAlmostEqual(database.get_effective_rate('GEL', 'CNY'), 2.57)
        self.assertAlmostEqual(database.get_effective_rate('CNY', 'GEL'), 1 / 2.60)

    def test_turkish_lira_is_supported_and_its_rates_are_editable(self):
        self.assertIn('TRY', database.SUPPORTED_CURRENCIES)
        pairs = {
            (item['base_currency'], item['quote_currency'])
            for item in database.get_pair_prices()
        }
        self.assertTrue({
            ('TRY', 'RUB'),
            ('TRY', 'GEL'),
            ('USD', 'TRY'),
            ('USDT', 'TRY'),
            ('TRY', 'AMD'),
            ('CNY', 'TRY'),
        }.issubset(pairs))

        database.set_pair_price('TRY', 'RUB', 'buy', 2)
        database.set_pair_price('TRY', 'RUB', 'sell', 2.2)
        self.assertAlmostEqual(database.get_effective_rate('TRY', 'RUB'), 2)
        self.assertAlmostEqual(database.get_effective_rate('RUB', 'TRY'), 1 / 2.2)

    def test_welcome_message_contains_custom_currency_and_processing_emojis(self):
        message = bot.build_user_welcome_text()
        for emoji_id in (
            '5404511834235511379',
            '5402232761379498401',
            '5404338910262242662',
            '5404338025498980316',
            '5404826243021449482',
            '5402210603643221006',
            '5404626307998854794',
            '5321231658156830001',
        ):
            self.assertIn(f'emoji-id="{emoji_id}"', message)
        self.assertIn('TRY — турецкая лира', message)
        self.assertIn('CNY — китайский юань', message)
        self.assertIn('USDT — цифровой доллар', message)
        self.assertIn('кнопку «Обмен»', message)
        self.assertIn('<b>Оплата товаров и инвойсов за рубежом</b>', message)
        self.assertIn('Alipay или WeChat', message)
        custom_emoji_fallbacks = re.findall(
            r'<tg-emoji emoji-id="\d+">([^<]+)</tg-emoji>',
            message,
        )
        self.assertTrue(custom_emoji_fallbacks)
        self.assertTrue(set(custom_emoji_fallbacks).issubset({
            '🇦🇲', '🇹🇷', '🇷🇺', '🇺🇸', '🇬🇪', '🇨🇳', '💵', '✨', '💱', '⏱️',
        }))

    def test_user_keyboard_has_mini_app_button_using_configured_url(self):
        keyboard = bot.get_user_reply_keyboard()
        mini_app_button = keyboard.keyboard[0][0]

        self.assertEqual(mini_app_button.text, '💱 Обмен')
        self.assertEqual(mini_app_button.web_app.url, bot.WEBAPP_URL)

    def test_user_list_paginates_ten_at_a_time_and_counts_all_users(self):
        for user_id in range(1, 24):
            database.register_user(user_id, f'user{user_id}', f'User {user_id}')

        self.assertEqual(database.count_users(), 23)
        first_page = database.get_users(limit=10, offset=0)
        second_page = database.get_users(limit=10, offset=10)
        third_page = database.get_users(limit=10, offset=20)

        self.assertEqual([len(first_page), len(second_page), len(third_page)], [10, 10, 3])
        self.assertEqual(
            len({user['user_id'] for user in first_page + second_page + third_page}),
            23,
        )
        self.assertEqual(len(database.get_users(limit=None)), 23)

    def test_buy_price_cannot_exceed_sell_price(self):
        database.set_pair_price('GEL', 'RUB', 'sell', 30)
        database.set_pair_price('GEL', 'RUB', 'buy', 28)

        with self.assertRaisesRegex(ValueError, "покупки"):
            database.set_pair_price('GEL', 'RUB', 'buy', 31)
        with self.assertRaisesRegex(ValueError, "продажи"):
            database.set_pair_price('GEL', 'RUB', 'sell', 27)
        with self.assertRaises(ValueError):
            database.set_pair_price('GEL', 'RUB', 'sell', 0)
        with self.assertRaises(ValueError):
            database.set_pair_price('GEL', 'USD', 'buy', 1)

    def test_contact_values_are_normalized_and_validated(self):
        self.assertEqual(bot.normalize_contact('telegram', ' @Example_Name '), '@Example_Name')
        self.assertEqual(bot.normalize_contact('whatsapp', '00 995 (555) 123-456'), '+995555123456')

        with self.assertRaisesRegex(ValueError, 'username'):
            bot.normalize_contact('telegram', '@abc')
        with self.assertRaisesRegex(ValueError, 'кодом страны'):
            bot.normalize_contact('whatsapp', '555')
        with self.assertRaisesRegex(ValueError, 'кодом страны'):
            bot.normalize_contact('whatsapp', '995555123456')
        with self.assertRaisesRegex(ValueError, 'Telegram или WhatsApp'):
            bot.normalize_contact('email', 'person@example.com')

    def test_legacy_database_migrates_current_directional_rates(self):
        fd, legacy_db_path = tempfile.mkstemp(suffix='.db')
        os.close(fd)
        try:
            conn = sqlite3.connect(legacy_db_path)
            try:
                conn.execute(
                    """
                    CREATE TABLE orders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER,
                        user_name TEXT,
                        direction TEXT,
                        from_curr TEXT,
                        to_curr TEXT,
                        amount_from REAL,
                        amount_to REAL,
                        status TEXT DEFAULT 'new',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE rates (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        from_curr TEXT NOT NULL,
                        to_curr TEXT NOT NULL,
                        rate REAL NOT NULL,
                        commission REAL DEFAULT 2,
                        UNIQUE(from_curr, to_curr)
                    )
                    """
                )
                conn.executemany(
                    """
                    INSERT INTO rates (from_curr, to_curr, rate, commission)
                    VALUES (?, ?, ?, 0)
                    """,
                    [('GEL', 'RUB', 30), ('RUB', 'GEL', 1 / 34)],
                )
                conn.commit()
            finally:
                conn.close()

            database.DB_PATH = legacy_db_path
            database.init_db()

            pair = next(
                item for item in database.get_pair_prices()
                if item['base_currency'] == 'GEL'
                and item['quote_currency'] == 'RUB'
            )
            self.assertAlmostEqual(pair['buy_rate'], 29.4)
            self.assertAlmostEqual(pair['sell_rate'], 1 / ((1 / 34) * 0.98))
            self.assertAlmostEqual(database.get_effective_rate('GEL', 'RUB'), 29.4)
            self.assertAlmostEqual(
                database.get_effective_rate('RUB', 'GEL'),
                1 / pair['sell_rate'],
            )
            migrated_conn = sqlite3.connect(legacy_db_path)
            try:
                migrated_order_columns = {
                    row[1]
                    for row in migrated_conn.execute(
                        "PRAGMA table_info(orders)"
                    ).fetchall()
                }
            finally:
                migrated_conn.close()
            self.assertIn('contact_method', migrated_order_columns)
            self.assertIn('contact_value', migrated_order_columns)
        finally:
            database.DB_PATH = self.db_path
            if os.path.exists(legacy_db_path):
                os.remove(legacy_db_path)

    def test_order_amount_is_recalculated_from_server_rate(self):
        database.set_pair_price('USD', 'RUB', 'buy', 85)
        database.set_pair_price('USD', 'RUB', 'sell', 87)

        async def no_send(*args, **kwargs):
            return True

        original_send = bot.safe_send_message
        bot.safe_send_message = no_send
        try:
            result = asyncio.run(bot.create_order(bot.OrderData(
                user_id=123456,
                user_name='alice',
                direction='USD → RUB',
                from_curr='USD',
                to_curr='RUB',
                amount_from=100,
                amount_to=999999,
                contact_method='telegram',
                contact_value='@alice_123',
                exchange_type='online',
            )))
        finally:
            bot.safe_send_message = original_send

        order = database.get_order(result['order_id'])
        self.assertAlmostEqual(order['amount_to'], 8500)
        self.assertEqual(order['contact_method'], 'telegram')
        self.assertEqual(order['contact_value'], '@alice_123')

    def test_offline_order_requests_are_rejected(self):
        with self.assertRaises(HTTPException) as error:
            asyncio.run(bot.create_order(bot.OrderData(
                user_id=123456,
                user_name='alice',
                direction='USD → RUB',
                from_curr='USD',
                to_curr='RUB',
                amount_from=100,
                amount_to=8500,
                contact_method='telegram',
                contact_value='@alice_123',
                exchange_type='offline',
            )))

        self.assertEqual(error.exception.status_code, 400)
        self.assertEqual(error.exception.detail, 'Доступен только онлайн-обмен')
        self.assertEqual(database.get_orders(limit=10), [])

    def test_admin_notification_uses_expected_admin_id_and_format(self):
        message = bot.build_new_order_admin_message(
            order_id=42,
            user_name='alice',
            user_id=123456,
            direction='USD -> RUB',
            amount_from=500.0,
            from_curr='USD',
            amount_to=43000.0,
            to_curr='RUB',
            notes='Скоро нужен обмен',
            contact_method='whatsapp',
            contact_value='+995555123456',
        )

        self.assertIn('Новая заявка', message)
        self.assertIn('USD -> RUB', message)
        self.assertIn('500.0 USD', message)
        self.assertIn('43000.0 RUB', message)
        self.assertIn('ID: 123456', message)
        self.assertIn('WhatsApp — +995555123456', message)


if __name__ == '__main__':
    unittest.main()

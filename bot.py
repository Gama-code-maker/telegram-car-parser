import os
import logging
import re
import time
import hashlib
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, ConversationHandler, filters
)

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.chrome.service import Service

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Токен бота из переменных окружения
BOT_TOKEN = os.environ.get('BOT_TOKEN')
if not BOT_TOKEN:
    raise ValueError("❌ BOT_TOKEN не установлен! Используйте: fly secrets set BOT_TOKEN=ваш_токен")

# Состояния разговора
BRAND, MODEL, YEAR_FROM, YEAR_TO, PRICE_FROM, PRICE_TO, PARSING = range(7)

# Хранилище данных пользователей
user_data = {}
shown_ads = {}
global_shown_ads = set()

class CarParser:
    def __init__(self):
        self.driver = None
    
    def setup_driver(self):
        """Настройка Chrome драйвера для Fly.io"""
        chrome_options = Options()
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--window-size=1920,1080")
        chrome_options.add_argument("--disable-blink-features=AutomationControlled")
        
        chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
        chrome_options.add_experimental_option("useAutomationExtension", False)
        
        chrome_options.add_argument("--user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
        
        service = Service(executable_path='/usr/local/bin/chromedriver')
        
        self.driver = webdriver.Chrome(service=service, options=chrome_options)
        self.wait = WebDriverWait(self.driver, 20)
        
        self.driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        logger.info("✅ ChromeDriver запущен")
    
    def parse_avito(self, search_params):
        """Парсим Avito"""
        if not self.driver:
            self.setup_driver()
        
        try:
            url = "https://www.avito.ru/all/avtomobili"
            params = []
            
            if search_params.get('brand'):
                params.append(f"q={search_params['brand']}")
            
            if search_params.get('price_from'):
                params.append(f"pmin={search_params['price_from']}")
            if search_params.get('price_to'):
                params.append(f"pmax={search_params['price_to']}")
            
            if params:
                url += "?" + "&".join(params)
            
            logger.info(f"🔍 Парсим Avito: {url}")
            self.driver.get(url)
            time.sleep(3)
            
            cars = []
            items = self.driver.find_elements(By.CSS_SELECTOR, '[data-marker="item"]')[:10]
            
            for item in items:
                try:
                    title_elem = item.find_element(By.CSS_SELECTOR, '[data-marker="item-title"]')
                    title = title_elem.text.strip()
                    
                    price_elem = item.find_element(By.CSS_SELECTOR, '[data-marker="item-price"]')
                    price = price_elem.text.strip()
                    
                    link_elem = item.find_element(By.CSS_SELECTOR, '[data-marker="item-title"]')
                    link = link_elem.get_attribute('href')
                    
                    location_elem = item.find_element(By.CSS_SELECTOR, '[data-marker="item-address"]')
                    location = location_elem.text.strip()
                    
                    cars.append({
                        'title': title,
                        'price': price,
                        'url': link,
                        'location': location,
                        'source': 'Avito'
                    })
                except:
                    continue
            
            return cars
            
        except Exception as e:
            logger.error(f"❌ Ошибка парсинга Avito: {e}")
            return []
    
    def parse_drom(self, search_params):
        """Парсим Drom"""
        if not self.driver:
            self.setup_driver()
        
        try:
            url = "https://auto.drom.ru"
            
            if search_params.get('brand'):
                brand = search_params['brand'].lower().replace(' ', '')
                url = f"https://auto.drom.ru/{brand}/"
            
            logger.info(f"🔍 Парсим Drom: {url}")
            self.driver.get(url)
            time.sleep(3)
            
            cars = []
            items = self.driver.find_elements(By.CSS_SELECTOR, '[data-ftid="bulls-list_bull"]')[:10]
            
            for item in items:
                try:
                    title_elem = item.find_element(By.CSS_SELECTOR, '[data-ftid="bull_title"]')
                    title = title_elem.text.strip()
                    
                    price_elem = item.find_element(By.CSS_SELECTOR, '[data-ftid="bull_price"]')
                    price = price_elem.text.strip()
                    
                    link = item.get_attribute('href')
                    if not link:
                        link_elem = item.find_element(By.CSS_SELECTOR, 'a')
                        link = link_elem.get_attribute('href')
                    
                    location_elem = item.find_element(By.CSS_SELECTOR, '[data-ftid="bull_location"]')
                    location = location_elem.text.strip()
                    
                    cars.append({
                        'title': title,
                        'price': price,
                        'url': link,
                        'location': location,
                        'source': 'Drom'
                    })
                except:
                    continue
            
            return cars
            
        except Exception as e:
            logger.error(f"❌ Ошибка парсинга Drom: {e}")
            return []
    
    def close(self):
        """Закрываем драйвер"""
        if self.driver:
            self.driver.quit()
            self.driver = None

parser = CarParser()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user = update.effective_user
    
    welcome_text = f"""
🚗 Привет, {user.first_name}!

Я помогу найти автомобили на Avito и Drom.

Нажмите кнопку ниже чтобы начать поиск!
    """
    
    keyboard = [[InlineKeyboardButton("🔍 Найти авто", callback_data="find_car")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(welcome_text, reply_markup=reply_markup)

async def find_car(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начинаем поиск"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    user_data[user_id] = {'brand': None}
    
    await query.edit_message_text(
        "🚗 Введите марку автомобиля:\n"
        "Например: Lada, Toyota, BMW",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("⏭️ Пропустить", callback_data="skip_brand")]
        ])
    )
    return BRAND

async def get_brand(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получаем марку"""
    user_id = update.effective_user.id
    brand = update.message.text.strip()
    
    user_data[user_id]['brand'] = brand
    
    await update.message.reply_text(
        f"✅ Ищем {brand}\n\n"
        "🔍 Начинаю поиск... Это займет 20-30 секунд.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 Новый поиск", callback_data="find_car")]
        ])
    )
    
    # Парсим
    try:
        cars = []
        
        # Парсим Avito
        avito_cars = parser.parse_avito(user_data[user_id])
        if avito_cars:
            cars.extend(avito_cars)
        
        # Парсим Drom
        drom_cars = parser.parse_drom(user_data[user_id])
        if drom_cars:
            cars.extend(drom_cars)
        
        parser.close()
        
        if not cars:
            await update.message.reply_text(
                "❌ По вашему запросу ничего не найдено.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 Новый поиск", callback_data="find_car")]
                ])
            )
            return ConversationHandler.END
        
        # Отправляем результаты
        await update.message.reply_text(f"✅ Найдено {len(cars)} объявлений:")
        
        for car in cars[:5]:  # Первые 5 объявлений
            message = f"""
🚗 {car['title']}
💰 {car['price']}
📍 {car['location']}
🔗 {car['url']}
📱 {car['source']}
"""
            await update.message.reply_text(
                message.strip(),
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔗 Открыть", url=car['url'])]
                ])
            )
            time.sleep(0.5)
        
        await update.message.reply_text(
            "🎯 Поиск завершен!",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 Новый поиск", callback_data="find_car")]
            ])
        )
        
    except Exception as e:
        logger.error(f"Ошибка: {e}")
        await update.message.reply_text(
            f"❌ Ошибка: {str(e)[:100]}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 Попробовать снова", callback_data="find_car")]
            ])
        )
    
    return ConversationHandler.END

async def skip_brand(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Пропускаем ввод марки"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    user_data[user_id] = {'brand': None}
    
    await query.edit_message_text(
        "🔍 Ищу все автомобили... Это займет 20-30 секунд.",
        reply_markup=None
    )
    
    try:
        cars = []
        avito_cars = parser.parse_avito({})
        if avito_cars:
            cars.extend(avito_cars)
        
        drom_cars = parser.parse_drom({})
        if drom_cars:
            cars.extend(drom_cars)
        
        parser.close()
        
        if not cars:
            await query.edit_message_text(
                "❌ Ничего не найдено.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔄 Новый поиск", callback_data="find_car")]
                ])
            )
            return ConversationHandler.END
        
        await query.edit_message_text(f"✅ Найдено {len(cars)} объявлений:")
        
        for car in cars[:5]:
            message = f"""
🚗 {car['title']}
💰 {car['price']}
📍 {car['location']}
🔗 {car['url']}
📱 {car['source']}
"""
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=message.strip(),
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔗 Открыть", url=car['url'])]
                ])
            )
            time.sleep(0.5)
        
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="🎯 Поиск завершен!",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 Новый поиск", callback_data="find_car")]
            ])
        )
        
    except Exception as e:
        logger.error(f"Ошибка: {e}")
        await query.edit_message_text(
            f"❌ Ошибка: {str(e)[:100]}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 Попробовать снова", callback_data="find_car")]
            ])
        )
    
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена"""
    parser.close()
    await update.message.reply_text("❌ Поиск отменен.")

def main():
    """Запуск бота"""
    application = Application.builder().token(BOT_TOKEN).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("cancel", cancel))
    
    conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(find_car, pattern="^find_car$")],
        states={
            BRAND: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_brand),
                CallbackQueryHandler(skip_brand, pattern="^skip_brand$")
            ]
        },
        fallbacks=[CommandHandler("cancel", cancel)]
    )
    
    application.add_handler(conv_handler)
    
    logger.info("🤖 Бот запущен...")
    application.run_polling()

if __name__ == '__main__':
    main()
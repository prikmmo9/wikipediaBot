import telebot
import wikipedia
import hashlib
import time
import os
import re
import html
from telebot import types
from dotenv import load_dotenv

# Загружаем переменные окружения из .env файла
load_dotenv()

# Получаем токен бота из переменной окружения
BOT_TOKEN = os.getenv('BOT_TOKEN')
if not BOT_TOKEN:
    raise ValueError("❌ BOT_TOKEN не найден в .env файле!")

bot = telebot.TeleBot(BOT_TOKEN)

# Получаем язык из .env или используем русский по умолчанию
LANGUAGE = os.getenv('LANGUAGE', 'ru')
current_language = LANGUAGE

# Настройка Wikipedia
wikipedia.set_lang(current_language)

# Словари для хранения данных
articles_cache = {}
pagination_cache = {}
CACHE_CLEANUP_INTERVAL = 600

def clean_text(text):
    """Очищает текст от лишних пробелов, переносов и HTML-сущностей"""
    if not text:
        return ""
    
    text = html.unescape(str(text))
    text = text.replace('*', '').replace('_', '').replace('`', '')
    text = re.sub(r'\n\s*\n', '\n\n', text)
    text = re.sub(r' +', ' ', text)
    
    lines = [line.strip() for line in text.split('\n')]
    text = '\n'.join(lines)
    
    return text.strip()

def create_short_id(text):
    """Создает короткий уникальный ID из текста (8 символов)"""
    return hashlib.md5(text.encode()).hexdigest()[:8]

def split_into_pages(text, page_size=3000):
    """Разбивает текст на страницы для пагинации"""
    if not text:
        return []
    
    text = str(text)
    if len(text) <= page_size:
        return [text]
    
    pages = []
    paragraphs = text.split('\n\n')
    
    current_page = ""
    for paragraph in paragraphs:
        if len(current_page) + len(paragraph) + 2 <= page_size:
            if current_page:
                current_page += "\n\n"
            current_page += paragraph
        else:
            if len(paragraph) > page_size:
                if current_page:
                    pages.append(current_page)
                    current_page = ""
                
                words = paragraph.split(' ')
                current_chunk = ""
                for word in words:
                    if len(current_chunk) + len(word) + 1 <= page_size:
                        if current_chunk:
                            current_chunk += " "
                        current_chunk += word
                    else:
                        if current_chunk:
                            pages.append(current_chunk)
                        current_chunk = word
                
                if current_chunk:
                    pages.append(current_chunk)
            else:
                if current_page:
                    pages.append(current_page)
                current_page = paragraph
    
    if current_page:
        pages.append(current_page)
    
    return pages

def save_article_to_cache(title, content):
    """Сохраняет статью в кэш и возвращает короткий ID"""
    short_id = create_short_id(title)
    
    text_pages = split_into_pages(content, 3000)
    
    articles_cache[short_id] = {
        'title': clean_text(title),
        'pages': text_pages,
        'total_pages': len(text_pages),
        'timestamp': time.time()
    }
    
    return short_id

def get_article_from_cache(short_id):
    """Получает статью из кэша по короткому ID"""
    if short_id in articles_cache:
        cached = articles_cache[short_id]
        if time.time() - cached['timestamp'] < 600:
            return cached
    return None

def save_pagination_data(user_id, short_id, page_num, total_pages):
    """Сохраняет данные пагинации"""
    key = f"{user_id}_{short_id}"
    pagination_cache[key] = {
        'page': page_num,
        'total': total_pages,
        'timestamp': time.time()
    }

def get_pagination_data(user_id, short_id):
    """Получает данные пагинации"""
    key = f"{user_id}_{short_id}"
    if key in pagination_cache:
        data = pagination_cache[key]
        if time.time() - data['timestamp'] < 600:
            return data
    return None

def cleanup_old_cache():
    """Очищает старые записи из кэшей"""
    current_time = time.time()
    
    to_remove = []
    for short_id, data in articles_cache.items():
        if current_time - data['timestamp'] > 600:
            to_remove.append(short_id)
    
    for short_id in to_remove:
        del articles_cache[short_id]
    
    to_remove = []
    for key, data in pagination_cache.items():
        if current_time - data['timestamp'] > 600:
            to_remove.append(key)
    
    for key in to_remove:
        del pagination_cache[key]

@bot.message_handler(commands=['start', 'help'])
def send_welcome(message):
    """Обработка команд /start и /help"""
    welcome_text = f"""
📚 *Википедия-бот с пагинацией*

Отправьте мне любую тему, и я найду статью в Википедии!

*Основные команды:*
/start, /help - это сообщение
/lang_ru - русский язык
/lang_en - английский язык
/search - поиск статей
/random - случайная статья
/status - статус бота

*Текущий язык:* {'Русский 🇷🇺' if current_language == 'ru' else 'English 🇬🇧'}

Просто напишите тему, и я покажу статью с возможностью листать страницы!

Используйте кнопки ◀️ и ▶️ для навигации по страницам!
    """
    
    bot.send_message(message.chat.id, welcome_text)

@bot.message_handler(commands=['lang_ru'])
def set_lang_ru(message):
    """Установить русский язык"""
    global current_language
    current_language = "ru"
    wikipedia.set_lang(current_language)
    bot.send_message(message.chat.id, "🇷🇺 Язык установлен: Русский")

@bot.message_handler(commands=['lang_en'])
def set_lang_en(message):
    """Установить английский язык"""
    global current_language
    current_language = "en"
    wikipedia.set_lang(current_language)
    bot.send_message(message.chat.id, "🇬🇧 Language set: English")

@bot.message_handler(commands=['random'])
def random_article(message):
    """Получить случайную статью"""
    try:
        status_msg = bot.send_message(message.chat.id, "🎲 Ищу случайную статью...")
        
        try:
            search_results = wikipedia.search("а", results=30)
            
            if search_results:
                import random
                random_title = random.choice(search_results)
                
                try:
                    page = wikipedia.page(random_title, auto_suggest=True, preload=True)
                    process_and_send_article(message.chat.id, page, status_msg.message_id)
                except wikipedia.DisambiguationError as e:
                    if e.options:
                        try:
                            page = wikipedia.page(e.options[0], auto_suggest=True, preload=True)
                            process_and_send_article(message.chat.id, page, status_msg.message_id)
                        except Exception as e:
                            bot.edit_message_text(f"❌ Ошибка: {str(e)}", 
                                                 message.chat.id, status_msg.message_id)
                    else:
                        bot.edit_message_text("❌ Не удалось получить случайную статью", 
                                             message.chat.id, status_msg.message_id)
                except Exception as e:
                    bot.edit_message_text(f"❌ Ошибка: {str(e)}", 
                                         message.chat.id, status_msg.message_id)
            else:
                import random
                popular_articles = ["Python", "Россия", "Солнце", "Математика", "История"]
                random_title = random.choice(popular_articles)
                
                try:
                    page = wikipedia.page(random_title, auto_suggest=True, preload=True)
                    process_and_send_article(message.chat.id, page, status_msg.message_id)
                except Exception as e:
                    bot.edit_message_text(f"❌ Ошибка при загрузке '{random_title}': {str(e)}", 
                                         message.chat.id, status_msg.message_id)
                    
        except Exception as e:
            bot.edit_message_text(f"❌ Ошибка при поиске случайной статьи: {str(e)}", 
                                 message.chat.id, status_msg.message_id)
            
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {str(e)}")

@bot.message_handler(commands=['search'])
def search_wiki(message):
    """Поиск статей по запросу"""
    try:
        query = message.text.replace('/search', '').strip()
        
        if not query:
            bot.send_message(message.chat.id, "Введите запрос после команды /search\nПример: /search Python")
            return
            
        show_search_results(message.chat.id, query)
        
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка поиска: {str(e)}")

@bot.message_handler(commands=['status'])
def status(message):
    """Статус бота"""
    cleanup_old_cache()
    lang_name = "Русский 🇷🇺" if current_language == "ru" else "English 🇬🇧"
    status_text = f"""
📊 Статус бота:
• Токен: {BOT_TOKEN[:10]}... (из .env)
• Язык: {lang_name}
• Статей в кэше: {len(articles_cache)}
• Данных пагинации: {len(pagination_cache)}
• Wikipedia доступна: Да
    """
    bot.send_message(message.chat.id, status_text)

@bot.message_handler(func=lambda m: True)
def handle_text(message):
    """Обработка текстовых запросов"""
    query = message.text.strip()
    
    if not query or query.startswith('/'):
        return
        
    try:
        status_msg = bot.send_message(message.chat.id, f"🔍 Ищу: {query}")
        
        try:
            page = wikipedia.page(query, auto_suggest=True, preload=True)
            process_and_send_article(message.chat.id, page, status_msg.message_id)
            
        except wikipedia.DisambiguationError as e:
            bot.delete_message(message.chat.id, status_msg.message_id)
            show_disambiguation(message.chat.id, query, e.options[:10])
            
        except wikipedia.PageError:
            bot.delete_message(message.chat.id, status_msg.message_id)
            show_search_results(message.chat.id, query)
            
        except Exception as e:
            bot.edit_message_text(f"❌ Ошибка: {str(e)}", 
                                 message.chat.id, status_msg.message_id)
            
    except Exception as e:
        bot.send_message(message.chat.id, f"❌ Ошибка: {str(e)}")

def process_and_send_article(chat_id, page, status_msg_id=None):
    """Обрабатывает статью и отправляет её"""
    try:
        if status_msg_id:
            try:
                bot.delete_message(chat_id, status_msg_id)
            except:
                pass
        
        content = page.content if hasattr(page, 'content') else page.summary
        cleaned_content = clean_text(content)
        
        short_id = save_article_to_cache(page.title, cleaned_content)
        article_data = get_article_from_cache(short_id)
        
        if not article_data:
            bot.send_message(chat_id, "❌ Ошибка при обработке статьи")
            return
        
        if hasattr(page, 'images') and page.images:
            for img_url in page.images:
                if img_url.lower().endswith(('.jpg', '.jpeg', '.png', '.gif', '.webp')):
                    if 'logo' not in img_url.lower() and 'icon' not in img_url.lower():
                        try:
                            bot.send_photo(chat_id, img_url, caption=f"📷 {article_data['title'][:100]}")
                            time.sleep(0.5)
                            break
                        except:
                            continue
        
        send_article_page(chat_id, short_id, 0)
            
    except Exception as e:
        error_msg = f"❌ Ошибка: {str(e)[:200]}"
        bot.send_message(chat_id, error_msg)

def send_article_page(chat_id, short_id, page_num, message_id=None):
    """Отправляет страницу статьи с пагинацией"""
    try:
        article_data = get_article_from_cache(short_id)
        if not article_data:
            bot.send_message(chat_id, "❌ Данные устарели, выполните поиск заново")
            return
        
        pages = article_data['pages']
        total_pages = article_data['total_pages']
        
        if page_num >= total_pages:
            page_num = total_pages - 1
        if page_num < 0:
            page_num = 0
        
        page_text = pages[page_num]
        
        header = f"📚 *{article_data['title']}*\n\n"
        
        if total_pages > 1:
            header += f"📄 Страница {page_num + 1} из {total_pages}\n\n"
        
        text = header + page_text
        
        save_pagination_data(chat_id, short_id, page_num, total_pages)
        
        markup = create_pagination_keyboard(short_id, page_num, total_pages)
        
        if message_id:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup)
        else:
            bot.send_message(chat_id, text, reply_markup=markup)
        
    except Exception as e:
        error_msg = f"❌ Ошибка при отображении страницы: {str(e)[:200]}"
        if message_id:
            bot.edit_message_text(error_msg, chat_id, message_id)
        else:
            bot.send_message(chat_id, error_msg)

def create_pagination_keyboard(short_id, current_page, total_pages):
    """Создает клавиатуру с пагинацией"""
    markup = types.InlineKeyboardMarkup(row_width=3)
    
    buttons = []
    
    if current_page > 0:
        buttons.append(types.InlineKeyboardButton(
            "◀️", 
            callback_data=f"p:{short_id}:{current_page-1}"
        ))
    
    buttons.append(types.InlineKeyboardButton(
        f"{current_page+1}/{total_pages}", 
        callback_data="noop"
    ))
    
    if current_page < total_pages - 1:
        buttons.append(types.InlineKeyboardButton(
            "▶️", 
            callback_data=f"p:{short_id}:{current_page+1}"
        ))
    
    markup.row(*buttons)
    
    return markup

def show_disambiguation(chat_id, query, options):
    """Показывает варианты при неоднозначности"""
    try:
        text = f"🔍 Выберите вариант для '{clean_text(query)}':\n\n"
        
        markup = types.InlineKeyboardMarkup(row_width=1)
        
        for i, option in enumerate(options[:8], 1):
            if not option:
                continue
                
            button_text = clean_text(option)[:50]
            if not button_text:
                continue
            
            option_id = create_short_id(option)
            
            markup.add(types.InlineKeyboardButton(
                f"{i}. {button_text}", 
                callback_data=f"s:{option_id}"
            ))
        
        if markup.keyboard:
            bot.send_message(chat_id, text, reply_markup=markup)
        else:
            bot.send_message(chat_id, "❌ Не удалось создать список вариантов")
        
    except Exception as e:
        bot.send_message(chat_id, f"❌ Ошибка: {str(e)}")

def show_search_results(chat_id, query):
    """Показывает результаты поиска"""
    try:
        search_results = wikipedia.search(query, results=8)
        
        if not search_results:
            bot.send_message(chat_id, f"❌ По запросу '{clean_text(query)}' ничего не найдено")
            return
        
        text = f"🔍 Результаты поиска для '{clean_text(query)}':\n\n"
        
        markup = types.InlineKeyboardMarkup(row_width=1)
        
        for i, result in enumerate(search_results[:6], 1):
            if not result:
                continue
                
            button_text = clean_text(result)[:50]
            if not button_text:
                continue
            
            result_id = create_short_id(result)
            
            markup.add(types.InlineKeyboardButton(
                f"{i}. {button_text}", 
                callback_data=f"s:{result_id}"
            ))
        
        if markup.keyboard:
            bot.send_message(chat_id, text, reply_markup=markup)
        else:
            bot.send_message(chat_id, "❌ Не удалось создать список результатов")
        
    except Exception as e:
        bot.send_message(chat_id, f"❌ Ошибка поиска: {str(e)}")

@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    """Обработка всех callback-кнопок"""
    try:
        data = call.data
        
        if data == "noop":
            bot.answer_callback_query(call.id)
            return
        
        elif data.startswith('p:'):
            parts = data.split(':')
            if len(parts) < 3:
                return
            
            short_id = parts[1]
            page_num = int(parts[2])
            
            bot.answer_callback_query(call.id, f"Страница {page_num + 1}")
            send_article_page(call.message.chat.id, short_id, page_num, call.message.message_id)
            
        elif data.startswith('s:'):
            option_id = data.replace('s:', '')
            
            found_article = None
            found_short_id = None
            for short_id, article_data in articles_cache.items():
                article_option_id = create_short_id(article_data['title'])
                if article_option_id == option_id:
                    found_article = article_data
                    found_short_id = short_id
                    break
            
            if not found_article:
                bot.answer_callback_query(call.id, "Статья не найдена, выполните поиск заново")
                return
            
            bot.answer_callback_query(call.id, f"Загружаю: {found_article['title'][:30]}...")
            
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except:
                pass
            
            msg = bot.send_message(call.message.chat.id, f"📥 Загружаю '{found_article['title'][:50]}'...")
            
            send_article_page(call.message.chat.id, found_short_id, 0, msg.message_id)
            
    except Exception as e:
        bot.answer_callback_query(call.id, f"Ошибка: {str(e)[:50]}")

if __name__ == "__main__":
    print("=" * 60)
    print("📚 Википедия-бот с пагинацией запущен")
    print(f"🌐 Язык: {current_language} ({'Русский' if current_language == 'ru' else 'English'})")
    print(f"🤖 Токен загружен из .env: {BOT_TOKEN[:10]}...")
    print("✅ .env файл успешно загружен")
    print("=" * 60)
    print("Для остановки: Ctrl+C")
    print("=" * 60)
    
    try:
        bot.infinity_polling(timeout=60, long_polling_timeout=60)
    except KeyboardInterrupt:
        print("\n🛑 Бот остановлен")
    except Exception as e:
        print(f"\n❌ Критическая ошибка: {e}")
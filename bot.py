import asyncio
import logging
from datetime import datetime
from typing import Optional

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, CallbackQuery, LabeledPrice, PreCheckoutQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import create_engine, Column, Integer, String, DateTime, BigInteger
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError
import config

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Инициализация бота и диспетчера
bot = Bot(token=config.BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Настройка базы данных SQLite
engine = create_engine('sqlite:///bot_database.db')
Base = declarative_base()
Session = sessionmaker(bind=engine)

class User(Base):
    __tablename__ = 'users'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, unique=True, nullable=False)
    username = Column(String)
    first_name = Column(String)
    stars_balance = Column(Integer, default=0)  # Внутренняя валюта
    total_stars_earned = Column(Integer, default=0)
    registered_at = Column(DateTime, default=datetime.utcnow)
    last_activity = Column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(engine)

# FSM состояния
class TransferStars(StatesGroup):
    waiting_for_user_id = State()
    waiting_for_amount = State()

# Вспомогательные функции для работы с БД
def get_or_create_user(user_id: int, username: str = None, first_name: str = None):
    session = Session()
    user = session.query(User).filter_by(user_id=user_id).first()
    
    if not user:
        user = User(
            user_id=user_id,
            username=username,
            first_name=first_name,
            stars_balance=100  # Бонус при регистрации
        )
        session.add(user)
        session.commit()
        logger.info(f"Новый пользователь зарегистрирован: {user_id}")
    
    return user

def update_user_activity(user_id: int):
    session = Session()
    session.query(User).filter_by(user_id=user_id).update(
        {"last_activity": datetime.utcnow()}
    )
    session.commit()
    session.close()

def add_stars(user_id: int, amount: int) -> bool:
    session = Session()
    try:
        user = session.query(User).filter_by(user_id=user_id).first()
        if user:
            user.stars_balance += amount
            user.total_stars_earned += amount
            session.commit()
            return True
    except Exception as e:
        logger.error(f"Ошибка при добавлении звёзд: {e}")
        session.rollback()
    finally:
        session.close()
    return False

def transfer_stars(from_user_id: int, to_user_id: int, amount: int) -> bool:
    session = Session()
    try:
        from_user = session.query(User).filter_by(user_id=from_user_id).first()
        to_user = session.query(User).filter_by(user_id=to_user_id).first()
        
        if from_user and to_user and from_user.stars_balance >= amount:
            from_user.stars_balance -= amount
            to_user.stars_balance += amount
            session.commit()
            return True
    except Exception as e:
        logger.error(f"Ошибка при переводе звёзд: {e}")
        session.rollback()
    finally:
        session.close()
    return False

def get_user_balance(user_id: int) -> int:
    session = Session()
    user = session.query(User).filter_by(user_id=user_id).first()
    balance = user.stars_balance if user else 0
    session.close()
    return balance

# Клавиатуры
def get_main_keyboard():
    builder = InlineKeyboardBuilder()
    builder.add(
        types.InlineKeyboardButton(text="⭐ Мой баланс", callback_data="balance"),
        types.InlineKeyboardButton(text="💫 Перевести звёзды", callback_data="transfer"),
        types.InlineKeyboardButton(text="💰 Купить звёзды", callback_data="buy_stars"),
        types.InlineKeyboardButton(text="📊 Статистика", callback_data="stats"),
        types.InlineKeyboardButton(text="🎁 Ежедневный бонус", callback_data="daily_bonus"),
        types.InlineKeyboardButton(text="❓ Помощь", callback_data="help")
    )
    builder.adjust(2)
    return builder.as_markup()

def get_support_keyboard():
    builder = InlineKeyboardBuilder()
    builder.add(
        types.InlineKeyboardButton(
            text="⭐ Поддержать 15 звёзд", 
            callback_data="donate_15"
        ),
        types.InlineKeyboardButton(
            text="✨ Поддержать 50 звёзд", 
            callback_data="donate_50"
        ),
        types.InlineKeyboardButton(
            text="🌟 Поддержать 100 звёзд", 
            callback_data="donate_100"
        ),
        types.InlineKeyboardButton(
            text="🔙 Назад", 
            callback_data="back_to_menu"
        )
    )
    builder.adjust(1)
    return builder.as_markup()

def get_buy_stars_keyboard():
    builder = InlineKeyboardBuilder()
    builder.add(
        types.InlineKeyboardButton(
            text="⭐ 15 звёзд - 15 XTR", 
            callback_data="buy_15"
        ),
        types.InlineKeyboardButton(
            text="✨ 50 звёзд - 45 XTR", 
            callback_data="buy_50"
        ),
        types.InlineKeyboardButton(
            text="🌟 100 звёзд - 85 XTR", 
            callback_data="buy_100"
        ),
        types.InlineKeyboardButton(
            text="🔙 Назад", 
            callback_data="back_to_menu"
        )
    )
    builder.adjust(1)
    return builder.as_markup()

# Обработчики команд
@dp.message(Command("start"))
async def cmd_start(message: Message):
    user = get_or_create_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name
    )
    
    welcome_text = (
        f"👋 Привет, {message.from_user.first_name}!\n\n"
        f"Я умный бот с внутренней валютой ⭐ Звёзды.\n\n"
        f"Твой текущий баланс: {user.stars_balance} ⭐\n\n"
        f"Что умею:\n"
        f"• Показывать баланс звёзд\n"
        f"• Переводить звёзды другим пользователям\n"
        f"• Покупать звёзды за Telegram Stars\n"
        f"• Получать ежедневные бонусы\n"
        f"• Поддерживать разработчика"
    )
    
    await message.answer(welcome_text, reply_markup=get_main_keyboard())

@dp.message(Command("help"))
async def cmd_help(message: Message):
    help_text = (
        "📚 Доступные команды:\n\n"
        "/start - Главное меню\n"
        "/balance - Мой баланс\n"
        "/transfer - Перевести звёзды\n"
        "/stats - Статистика\n"
        "/daily - Ежедневный бонус\n"
        "/support - Поддержать проект\n\n"
        "Используй кнопки меню для навигации!"
    )
    await message.answer(help_text)

# Обработчики callback-запросов
@dp.callback_query(F.data == "balance")
async def process_balance(callback: CallbackQuery):
    balance = get_user_balance(callback.from_user.id)
    await callback.message.edit_text(
        f"💰 Твой баланс: {balance} ⭐\n\n"
        f"Заработано всего: {balance} ⭐",
        reply_markup=get_main_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data == "transfer")
async def process_transfer_start(callback: CallbackQuery, state: FSMContext):
    await state.set_state(TransferStars.waiting_for_user_id)
    await callback.message.edit_text(
        "📤 Введите ID пользователя, которому хотите перевести звёзды:\n\n"
        "(ID можно узнать в @userinfobot)",
        reply_markup=InlineKeyboardBuilder().add(
            types.InlineKeyboardButton(text="🔙 Отмена", callback_data="back_to_menu")
        ).as_markup()
    )
    await callback.answer()

@dp.message(TransferStars.waiting_for_user_id)
async def process_transfer_user_id(message: Message, state: FSMContext):
    try:
        target_user_id = int(message.text)
        await state.update_data(target_user_id=target_user_id)
        await state.set_state(TransferStars.waiting_for_amount)
        
        await message.answer(
            "💫 Введите количество звёзд для перевода:",
            reply_markup=InlineKeyboardBuilder().add(
                types.InlineKeyboardButton(text="🔙 Отмена", callback_data="back_to_menu")
            ).as_markup()
        )
    except ValueError:
        await message.answer("❌ Пожалуйста, введите корректный ID пользователя (только цифры)")

@dp.message(TransferStars.waiting_for_amount)
async def process_transfer_amount(message: Message, state: FSMContext):
    try:
        amount = int(message.text)
        if amount <= 0:
            await message.answer("❌ Сумма должна быть положительной!")
            return
        
        data = await state.get_data()
        target_user_id = data['target_user_id']
        current_user_id = message.from_user.id
        
        if current_user_id == target_user_id:
            await message.answer("❌ Нельзя перевести звёзды самому себе!")
            await state.clear()
            return
        
        current_balance = get_user_balance(current_user_id)
        if current_balance < amount:
            await message.answer(f"❌ Недостаточно звёзд! Твой баланс: {current_balance} ⭐")
            await state.clear()
            return
        
        if transfer_stars(current_user_id, target_user_id, amount):
            new_balance = get_user_balance(current_user_id)
            await message.answer(
                f"✅ Перевод выполнен успешно!\n"
                f"Переведено: {amount} ⭐\n"
                f"Твой новый баланс: {new_balance} ⭐"
            )
            
            # Уведомление получателя
            try:
                await bot.send_message(
                    target_user_id,
                    f"🎉 Вам перевели {amount} ⭐ от пользователя {message.from_user.first_name}!"
                )
            except:
                pass
        else:
            await message.answer("❌ Ошибка при переводе. Проверьте ID получателя.")
        
        await state.clear()
    except ValueError:
        await message.answer("❌ Пожалуйста, введите корректную сумму (только цифры)")

@dp.callback_query(F.data == "buy_stars")
async def process_buy_stars(callback: CallbackQuery):
    await callback.message.edit_text(
        "💎 Купить звёзды за Telegram Stars:\n\n"
        "Выберите пакет:",
        reply_markup=get_buy_stars_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("buy_"))
async def process_stars_purchase(callback: CallbackQuery):
    amount_map = {
        "buy_15": (15, 15),
        "buy_50": (50, 45),
        "buy_100": (100, 85)
    }
    
    stars_amount, price = amount_map[callback.data]
    
    prices = [LabeledPrice(label=f"⭐ {stars_amount} звёзд", amount=price)]
    
    await bot.send_invoice(
        chat_id=callback.message.chat.id,
        title=f"Покупка {stars_amount} звёзд",
        description=f"Пополнение баланса на {stars_amount} внутренних звёзд",
        payload=f"stars_purchase_{stars_amount}",
        provider_token="",  # Для Telegram Stars оставляем пустым
        currency="XTR",      # Специальная валюта для Telegram Stars
        prices=prices,
        start_parameter="create_invoice_stars"
    )
    
    await callback.answer()

@dp.pre_checkout_query()
async def process_pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await bot.answer_pre_checkout_query(pre_checkout_query.id, ok=True)

@dp.message(F.successful_payment)
async def process_successful_payment(message: Message):
    payload = message.successful_payment.invoice_payload
    stars_amount = int(payload.split('_')[-1])
    
    if add_stars(message.from_user.id, stars_amount):
        new_balance = get_user_balance(message.from_user.id)
        await message.answer(
            f"✅ Оплата прошла успешно!\n"
            f"Вам начислено: {stars_amount} ⭐\n"
            f"Новый баланс: {new_balance} ⭐"
        )
    else:
        await message.answer("❌ Ошибка при начислении звёзд. Обратитесь в поддержку.")

@dp.callback_query(F.data == "stats")
async def process_stats(callback: CallbackQuery):
    session = Session()
    total_users = session.query(User).count()
    total_stars = session.query(User).with_entities(User.total_stars_earned).all()
    total_stars_sum = sum(stars[0] for stars in total_stars)
    session.close()
    
    user_balance = get_user_balance(callback.from_user.id)
    
    stats_text = (
        f"📊 Статистика бота:\n\n"
        f"👥 Всего пользователей: {total_users}\n"
        f"💫 Всего выдано звёзд: {total_stars_sum} ⭐\n"
        f"💰 Твой баланс: {user_balance} ⭐"
    )
    
    await callback.message.edit_text(stats_text, reply_markup=get_main_keyboard())
    await callback.answer()

@dp.callback_query(F.data == "daily_bonus")
async def process_daily_bonus(callback: CallbackQuery):
    # Здесь можно добавить проверку на получение бонуса раз в 24 часа
    bonus_amount = 10
    
    if add_stars(callback.from_user.id, bonus_amount):
        new_balance = get_user_balance(callback.from_user.id)
        await callback.message.edit_text(
            f"🎁 Ежедневный бонус получен!\n"
            f"+{bonus_amount} ⭐ зачислено на баланс\n"
            f"Текущий баланс: {new_balance} ⭐",
            reply_markup=get_main_keyboard()
        )
    else:
        await callback.message.edit_text(
            "❌ Ошибка при получении бонуса",
            reply_markup=get_main_keyboard()
        )
    
    await callback.answer()

@dp.callback_query(F.data == "help")
async def process_help(callback: CallbackQuery):
    help_text = (
        "❓ Помощь по боту:\n\n"
        "⭐ Звёзды - внутренняя валюта бота\n"
        "💫 Их можно зарабатывать и тратить\n"
        "📤 Переводить другим пользователям\n"
        "💰 Покупать за Telegram Stars\n"
        "🎁 Получать ежедневные бонусы\n\n"
        "По всем вопросам: @username"
    )
    
    keyboard = InlineKeyboardBuilder()
    keyboard.add(
        types.InlineKeyboardButton(text="⭐ Поддержать", callback_data="support"),
        types.InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu")
    )
    
    await callback.message.edit_text(help_text, reply_markup=keyboard.as_markup())
    await callback.answer()

@dp.callback_query(F.data == "support")
async def process_support(callback: CallbackQuery):
    await callback.message.edit_text(
        "🤝 Поддержите развитие бота!\n\n"
        "Выберите сумму поддержки:",
        reply_markup=get_support_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("donate_"))
async def process_donate(callback: CallbackQuery):
    amount_map = {
        "donate_15": 15,
        "donate_50": 50,
        "donate_100": 100
    }
    
    amount = amount_map[callback.data]
    developer_id = config.DEVELOPER_ID  # ID разработчика для получения донатов
    
    if transfer_stars(callback.from_user.id, developer_id, amount):
        await callback.message.edit_text(
            f"🙏 Спасибо за поддержку!\n"
            f"Переведено: {amount} ⭐ разработчику",
            reply_markup=get_main_keyboard()
        )
    else:
        current_balance = get_user_balance(callback.from_user.id)
        await callback.message.edit_text(
            f"❌ Недостаточно звёзд! Твой баланс: {current_balance} ⭐\n"
            f"Пополни баланс в разделе покупки звёзд.",
            reply_markup=get_main_keyboard()
        )
    
    await callback.answer()

@dp.callback_query(F.data == "back_to_menu")
async def process_back_to_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    balance = get_user_balance(callback.from_user.id)
    await callback.message.edit_text(
        f"🏠 Главное меню\n\nТвой баланс: {balance} ⭐",
        reply_markup=get_main_keyboard()
    )
    await callback.answer()

# Запуск бота
async def main():
    logger.info("Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
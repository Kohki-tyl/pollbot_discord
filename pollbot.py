import datetime
import os
import discord
from discord.ext import tasks, commands

# タイムゾーンの定義 (日本時間: JST)
JST = datetime.timezone(datetime.timedelta(hours=9))

# 必要なインテントの設定
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

class FullPartyBot(commands.Bot):
    def __init__(self, *args, **kwargs):
        # プレフィックスコマンドは使用せず自前パースするため、ダミーとして "!" を指定
        super().__init__(command_prefix="!", intents=intents, *args, **kwargs)
        
        # 状態管理用プロパティの初期化
        self.target_time = None
        self.party_members = []
        self.remind_user_ids = []
        self.is_first_vote = True
        self.required_slots = 5
        self.target_channel_id = 860409295924887573  # チャンネルIDを指定

    async def setup_hook(self):
        # Botの初期化・バックグラウンドタスクの開始
        self.reminder_loop.start()

    async def on_ready(self):
        print(f"ログインしました: {self.user}")
        now_str = datetime.datetime.now(JST).strftime("%H:%M")
        print(f"起動時刻 (JST): {now_str}")
        
        channel = self.get_channel(self.target_channel_id)
        if channel:
            await channel.send("!help と入力することでbotの使用方法を見ることができます")

    @staticmethod
    def get_mention(user_id: int) -> str:
        """ユーザーIDをメンション形式の文字列に変換"""
        return f"<@{user_id}>"


bot = FullPartyBot()

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    if message.channel.id != bot.target_channel_id:
        return

    content = message.content

    # ヘルプコマンド
    if content == '!help':
        embed = discord.Embed(
            title="仕様書",
            description=(
                "・`!full_時間(00:00~23:59)` でフルパの投票を行うことができます。\n"
                "・フルパが可能になった場合、時間にメンションするかを問います。\n"
                "・指定のリアクションをつけた場合フルパの時間にメンションします。\n"
                "・`!off remind` かリアクションを外すことでメンションをオフにすることができます。\n"
                "・すべての機能は翌日の 00:00 にリセットされます。"
            ),
            color=discord.Colour.blue()
        )
        await message.channel.send(embed=embed)
        return

    # 募集コマンド
    if content.startswith('!full_'):
        command_parts = content.split("_")
        if len(command_parts) > 1 and len(command_parts[1]) == 5:
            if bot.is_first_vote:
                bot.is_first_vote = False
                bot.target_time = command_parts[1]
                
                embed = discord.Embed(
                    title="投票",
                    description=f"フルパ募集時間: {bot.target_time}",
                    color=discord.Colour.blue()
                )
                vote_message = await message.channel.send(embed=embed)
                await vote_message.add_reaction("⭕")
            else:
                await message.channel.send("本日はすでに投票が行われています")
        return

    # リマインドオフコマンド
    if content == '!off remind':
        bot.remind_user_ids = []
        await message.channel.send("リマインド設定をすべてオフにしました。")
        return


@bot.event
async def on_reaction_add(reaction: discord.Reaction, user: discord.User):
    if user == bot.user:
        return

    if reaction.message.channel.id != bot.target_channel_id:
        return

    # 参加表明リアクション
    if reaction.emoji == "⭕":
        if user.id not in bot.party_members:
            bot.party_members.append(user.id)
            print(f"現在のエントリーメンバー: {bot.party_members}")
            
        if len(bot.party_members) == bot.required_slots:
            # メンション文字列の生成
            mentions = "".join([bot.get_mention(uid) for uid in bot.party_members])
            text = f"{bot.target_time} にリマインドしますか？\n対象者: {mentions}"
            
            embed = discord.Embed(
                title="リマインド",
                description=text,
                color=discord.Colour.blue()
            )
            remind_message = await reaction.message.channel.send(embed=embed)
            await remind_message.add_reaction("✅")
            
            # リマインド確認を出した時点でメンバーリストをクリア
            bot.party_members = []
            
        elif len(bot.party_members) > bot.required_slots:
            await reaction.message.channel.send("上限人数に達しています")

    # リマインド登録リアクション
    elif reaction.emoji == "✅":
        if user.id not in bot.remind_user_ids:
            bot.remind_user_ids.append(user.id)


@bot.event
async def on_raw_reaction_remove(payload: discord.RawReactionActionEvent):
    if payload.user_id == bot.user.id:
        return

    if payload.channel_id != bot.target_channel_id:
        return

    emoji_str = str(payload.emoji)
    
    if emoji_str == "⭕":
        if payload.user_id in bot.party_members:
            bot.party_members.remove(payload.user_id)
            
    elif emoji_str == "✅":
        if payload.user_id in bot.remind_user_ids:
            bot.remind_user_ids.remove(payload.user_id)


# 定期実行タスク (60秒に1回ループ)
@tasks.loop(seconds=60)
async def reminder_loop():
    # Botの内部キャッシュが整うまで待機
    await bot.wait_until_ready()
    
    now_str = datetime.datetime.now(JST).strftime("%H:%M")
    
    # 募集時間に到達した場合のメンション処理
    if bot.target_time and now_str == bot.target_time:
        if bot.remind_user_ids:
            channel = bot.get_channel(bot.target_channel_id)
            if channel:
                mentions_str = " ".join([bot.get_mention(uid) for uid in bot.remind_user_ids])
                await channel.send(f"時間になりました！ {mentions_str}")
                # 連続送信を防ぐため、ターゲット時間をクリア
                bot.target_time = None

    # 00:00 にステートを自動リセット
    if now_str == "00:00":
        bot.target_time = None
        bot.remind_user_ids = []
        bot.party_members = []
        bot.is_first_vote = True
        print("日次リセットが実行されました。")


# --- 実行セクション ---
TOKEN = os.getenv('DISCORD_BOT_TOKEN')
bot.run(TOKEN)
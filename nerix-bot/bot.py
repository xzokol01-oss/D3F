import asyncio
import os
import sys
import tempfile
import uuid

import discord
from discord import app_commands

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def loadEnvFile(path):
	if not os.path.exists(path):
		return
	with open(path, encoding="utf-8") as envFile:
		for line in envFile:
			line = line.strip()
			if not line or line.startswith("#") or "=" not in line:
				continue
			key, value = line.split("=", 1)
			os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# Token comes from .env (never committed) or the environment
loadEnvFile(os.path.join(BASE_DIR, ".env"))
TOKEN = os.getenv("DISCORD_TOKEN")
if not TOKEN:
	sys.exit("DISCORD_TOKEN missing. Put it in nerix-bot/.env")
MAIN_PY = os.path.join(BASE_DIR, "main.py")
TIMEOUT = 180
MAX_SIZE = 5 * 1024 * 1024

intents = discord.Intents.default()
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

# Only one deobfuscation at a time so the phone doesn't freeze
lock = asyncio.Semaphore(1)


async def runDeobfuscator(inputPath, outputPath, rename, keepAntiTamper):
	args = [sys.executable, MAIN_PY, inputPath, "-o", outputPath]
	if rename:
		args.append("--rename")
	if keepAntiTamper:
		args.append("--keep-anti-tamper")

	process = await asyncio.create_subprocess_exec(
		*args,
		cwd=BASE_DIR,
		stdout=asyncio.subprocess.PIPE,
		stderr=asyncio.subprocess.STDOUT,
	)
	try:
		stdout, _ = await asyncio.wait_for(process.communicate(), timeout=TIMEOUT)
	except asyncio.TimeoutError:
		process.kill()
		return False, "انتهى الوقت (Timeout)."

	log = stdout.decode(errors="ignore")
	return process.returncode == 0 and os.path.exists(outputPath), log


@tree.command(name="deobf", description="فك تشفير سكربت NerixLua")
@app_commands.describe(
	file="ملف .lua أو .txt المشفّر",
	rename="إعادة تسمية المتغيرات",
	keep_anti_tamper="إبقاء فحوصات الحماية",
)
async def deobf(interaction: discord.Interaction, file: discord.Attachment, rename: bool = False, keep_anti_tamper: bool = False):
	if file.size > MAX_SIZE:
		return await interaction.response.send_message("الملف كبير جداً (الحد 5MB).", ephemeral=True)

	await interaction.response.defer(thinking=True)

	async with lock:
		with tempfile.TemporaryDirectory() as tmp:
			jobId = uuid.uuid4().hex[:8]
			inputPath = os.path.join(tmp, f"in_{jobId}.lua")
			outputPath = os.path.join(tmp, f"deobf_{jobId}.lua")
			await file.save(inputPath)

			ok, log = await runDeobfuscator(inputPath, outputPath, rename, keep_anti_tamper)

			if not ok:
				tail = log[-1500:] if log else "خطأ غير معروف."
				return await interaction.followup.send(f"فشل فك التشفير:\n```\n{tail}\n```")

			await interaction.followup.send(
				content=f"✅ تم فك تشفير `{file.filename}`",
				file=discord.File(outputPath, filename=f"deobf_{file.filename.rsplit('.', 1)[0]}.lua"),
			)


@client.event
async def on_ready():
	await tree.sync()
	print(f"Logged in as {client.user}")


client.run(TOKEN)

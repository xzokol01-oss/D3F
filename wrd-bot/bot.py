import asyncio
import os
import sys
import tempfile
import uuid

import discord
from discord import app_commands

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEOBFUSCATOR = os.path.join(BASE_DIR, "deobfuscate.py")
TIMEOUT = 180
MAX_SIZE = 5 * 1024 * 1024

# Best output first; falls back when later stages fail
OUTPUT_PRIORITY = ("script", "lifted", "structured", "clean", "decoded")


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
	sys.exit("DISCORD_TOKEN missing. Put it in wrd-bot/.env")

intents = discord.Intents.default()
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

# One job at a time so the phone doesn't freeze
lock = asyncio.Semaphore(1)


async def runDeobfuscator(inputPath, outputDir, withBlocks):
	args = [sys.executable, DEOBFUSCATOR, inputPath, "-o", outputDir]
	if not withBlocks:
		args.append("--no-blocks")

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
		return "انتهى الوقت (Timeout)."
	return stdout.decode(errors="ignore")


def pickOutput(outputDir, stem):
	for stage in OUTPUT_PRIORITY:
		path = os.path.join(outputDir, f"{stem}.{stage}.lua")
		if os.path.exists(path) and os.path.getsize(path) > 0:
			return path, stage
	return None, None


@tree.command(name="deobf", description="فك تشفير سكربت WeAreDevs / Prometheus")
@app_commands.describe(
	file="ملف .lua أو .txt المشفّر",
	full_vm="تحليل الـ VM كامل (أبطأ)",
)
async def deobf(interaction: discord.Interaction, file: discord.Attachment, full_vm: bool = True):
	if file.size > MAX_SIZE:
		return await interaction.response.send_message("الملف كبير جداً (الحد 5MB).", ephemeral=True)

	await interaction.response.defer(thinking=True)

	async with lock:
		with tempfile.TemporaryDirectory() as tmp:
			stem = f"in_{uuid.uuid4().hex[:8]}"
			inputPath = os.path.join(tmp, f"{stem}.lua")
			outputDir = os.path.join(tmp, "out")
			await file.save(inputPath)

			log = await runDeobfuscator(inputPath, outputDir, full_vm)
			outputPath, stage = pickOutput(outputDir, stem)

			if not outputPath:
				tail = log[-1500:] if log else "خطأ غير معروف."
				return await interaction.followup.send(f"فشل فك التشفير:\n```\n{tail}\n```")

			baseName = file.filename.rsplit(".", 1)[0]
			note = "" if stage == "script" else f"\n⚠️ فك جزئي (مرحلة `{stage}`)."
			await interaction.followup.send(
				content=f"✅ `{file.filename}`{note}",
				file=discord.File(outputPath, filename=f"deobf_{baseName}.lua"),
			)


@client.event
async def on_ready():
	await tree.sync()
	print(f"Logged in as {client.user}")


client.run(TOKEN)

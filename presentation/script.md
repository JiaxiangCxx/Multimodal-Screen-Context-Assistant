# ScreenSense: speaker script

About 11.5 minutes of talking for slides 1–14 (the times add up to 695 s), which leaves room in the 13-minute
slot, then questions. For every slide: the point in Chinese (for us), the point in one English sentence, and what
to say. The speaker notes in the PPTX are copied from this file.

## Slide 1 · Title · 20 s
**要点：** 项目名称，一句话说清楚我们做什么。
**Point:** ScreenSense finds the earlier screenshot behind an error, boxes the line, and can ask AI how to fix it.
**Say:** Hi, we are Group 4, and our project is ScreenSense. When a program fails, ScreenSense finds the earlier
screenshot that shows the line that caused the error, puts a box on that line, and can ask AI how to fix it.

## Slide 2 · Have You Ever Had This Happen? · 50 s
**要点：** 用行车记录仪做比喻，引出问题：报错的位置不是犯错的位置。
**Point:** The error shows where the program stopped, not where you made the mistake; a "dashcam for your screen" can rewind to the cause.
**Say:** Has this ever happened to you? You edit a config file, read some docs, and ten minutes later your
program fails. The error tells you where the program stopped, not where you made the mistake. So you scroll
back and try to remember what you typed. Our idea is a dashcam for your screen. It keeps recording, but only
the windows you approve. When an error appears, it rewinds to the moment that caused it.

## Slide 3 · Problem · 50 s
**要点：** 用一个例子说明问题，并给出两步目标：1. 框出出错的那一行；2. 让 AI 告诉你怎么修。
**Point:** The mistake happened earlier in another window; our goal is to box that line, then use AI to guide the fix.
**Say:** Here is an example. Twenty-one seconds ago the user typed a file name with a typo in config.py:
studnets instead of students. Then they looked at a README and a terminal, which show the correct name. Now
the program fails. Today's AI assistants only see the current screen, so the user has to find that old line
alone. Our goal has two steps. One: from the error alone, find the earlier screenshot and draw a box on the
line that caused it. Two: use AI to explain how to fix it.

## Slide 4 · Why Is This Hard? · 50 s
**要点：** 只"按报错里的词去搜"行不通：错误可能只差一个字母；别的窗口有很像的假线索；有的报错里根本没有线索词。
**Point:** Searching old screenshots for the error's words fails: one-letter typos, look-alike windows, and errors that share no words with the cause.
**Say:** Why is this hard? A simple idea is to search old screenshots for words from the error. These three
real examples show why that fails. Left: the cause is one wrong letter, inventry instead of inventory. Easy to
miss. Middle: the same error, but this window is the project docs, not the cause. It has similar words, so a
word search can pick it; the orange box marks this look-alike. Right: the error says a string cannot be used
as an integer. The cause is EPOCHS equals "10" in quotes. The error never says EPOCHS, so there is nothing to
search for; you have to understand the code. And all of this must stay private.

## Slide 5 · Task · 50 s
**要点：** 任务定义：输入是录下来的截图，输出是出错的那张截图加上框；打分看"截图选对没有"和"框对没有"。
**Point:** Input: the recorded screenshots ending with the error; output: the causing screenshot with a box; we score the screenshot and the box.
**Say:** Here is the task on one real example. The input is every screenshot recorded from the approved
windows; the last one shows the error: no module named matpletlib. The output is the earlier screenshot that
caused it, twenty-one seconds before, with a box on the import line, where matplotlib was typed as matpletlib. We score two things. Did we pick the right
screenshot? That is Top-1. Does the box cover the right line, with at least half overlap? That is Loc at 0.5.
We also report precision and recall over all screenshots.

## Slide 6 · Dataset 1: ScreenSense-Bench · 50 s
**要点：** 没有现成的数据，所以我们自己生成了一个：320 段录屏、2028 张截图、8 种错误；每种 40 段，分成训练 25、验证 6、测试 9，合计训练 200、验证 48、测试 72。每张截图都有精确标签。
**Point:** No public dataset exists, so we generated 320 labelled recordings (200 train / 48 validation / 72 test) with exact line boxes.
**Say:** There is no public dataset that links screen recordings to the cause of an error, so we built one,
ScreenSense-Bench. Each recording is one case, like the strip on the top left: a few screenshots, and at the end
the error in red; the green one shows the line that caused it. We made 320 recordings with 2,028 screenshots and
eight types of Python and Node.js errors, 40 per type. We split them into 200 for training, 48 for validation
and 72 for testing, as the table shows. Because we generate the screens, every screenshot has an exact label:
does it show the causing line, and where is it. We also added look-alike windows and different themes, fonts
and screen sizes to make it harder.

## Slide 7 · Dataset 2: Real VS Code Screenshots · 35 s
**要点：** 第二个数据集是真实的 VS Code 截图，只用来测试（275 道题、1288 张截图、127 个项目、6 种错误），检验模型在真实屏幕上能不能用。
**Point:** To check real screens, we test on 275 cases (1,288 screenshots) built from real VS Code screenshots that we never train on.
**Say:** Our own test set looks like our training data, so we also test on real screenshots. CodeSCAN is a
public set of real VS Code screenshots with exact line boxes. From it we built 275 test cases with 1,288
screenshots from 127 projects and six error types. In each case one real line is the cause, we create the
matching error, and other files from the same project are the look-alikes. All 275 are test data; we never train
on them.

## Slide 8 · System Architecture · 60 s
**要点：** 系统怎么工作：上面一行一直在录（只录允许的窗口，存截图、文字和图像特征）；下面一行在报错时找原因，用我们最终的轻量版本：小网络先挑出最可疑的 3 张，再由 4 位的 Qwen3-VL-2B 选出一张并框出那一行，在笔记本上大约 5 秒。为什么用 OCR：我们第一版就用它，免费、快、在本机 CPU 上就能跑，而且能给出每一行字在截图上的精确位置，画框靠的就是它。但它也是我们的弱点：在真实截图上它只认出了 38.5% 的出错行（我们自己的数据是 95.8%），这就是第二个数据集上框不准的原因。
**Point:** Recording keeps screenshots, OCR text and image features locally; on an error, the reranker keeps 3 screenshots and the 4-bit Qwen3-VL-2B boxes the line in about 5 seconds. OCR gives the box positions, which is also why boxes fail on real screenshots.
**Say:** This is the system. The top row runs all the time: the user approves windows, we check on every frame
that it is still the same window, save one screenshot per second, drop duplicates, read the text with OCR, and
already compute the image part for Qwen, all on the user's computer. Why OCR? Our first version already used
it, it is free and fast on a normal CPU, and it tells us where every text line is on the screenshot, which is
exactly what we need to draw the box. But it is also our weak point: on real VS Code screenshots, OCR finds the
causing line as a clean text row only 38.5% of the time, compared with 95.8% on our own data. That is why our
boxes are worse on the real-screenshot dataset. The bottom row runs when an error appears. This is our final,
lightweight version: the small reranker keeps the three most likely screenshots, then the 4-bit Qwen3-VL-2B
picks one and boxes the line, in about five seconds on an 8 GB MacBook. Our desktop app now runs this same version.

## Slide 9 · Our App · 40 s
**要点：** 这是我们真实的 App（8 GB 的 MacBook）。左边是主界面：先批准要录的窗口，再开始录，每秒一张截图，只存在本机。右边是悬浮助手：报错后点 “Find my earlier mistake”，reranker 先挑出最可疑的 3 张截图，再由 4 位的 Qwen3-VL-2B 选出一张并框出那一行，全部在笔记本上完成；之后用户可以选择让 Claude 解释怎么改。完整录屏在我们的演示网页上。
**Point:** This is our app: approve a window, record it, and after an error the assistant shows the earlier screenshot with the causing line boxed, all on the laptop.
**Say:** This is our real app, running on an 8 GB MacBook. On the left is the dashboard: you approve the windows
ScreenSense may record and start recording, one screenshot per second, stored only on your computer. On the right
is the floating assistant. When an error appears, you click "Find my earlier mistake". Our reranker keeps the three
most likely screenshots, and the 4-bit Qwen3-VL-2B picks one and boxes the causing line, here the typo in
config.py. All of this runs on the laptop. Only if you agree does Claude explain the fix. The full recording of
this run is on our demo page.

## Slide 10 · Find, Then Explain · 55 s
**要点：** 两步：第 1 步找位置，在本地运行，是本项目改进和评估的部分；第 2 步可选，用户同意后让 AI 解释怎么修。为什么只做第 1 步就够：只要找对了那一行，AI 就能给出正确的改法（演示里 Claude 9 个例子全部改对）；难的是"找到"那一行。
**Point:** Step 1 finds the line locally and is what we improve and measure, because once the right line is found, AI gives the correct fix (Claude fixed all 9 demo examples).
**Say:** ScreenSense works in two steps. Step 1 finds where the mistake is, and it runs on your computer. Our
first version, from the earlier checkpoints, did this with hand-written text rules; in this project we replace
those rules with learned models. Step 2 is optional. Only if you click AI analysis and agree, the found
screenshot and its text are sent to Claude or OpenAI, which explains the cause and how to fix it. Why do we
focus on Step 1? Because once the right line is found, the AI can tell you the correct fix. In our demo, Claude
gave the correct fix for all nine examples. The hard part is finding that line. Often the boxed line alone is
already enough: once you see studnets in the box, you know it should be students.

## Slide 11 · Results: Methods on Dataset 1 and Dataset 2 · 90 s
**要点：** 每行是一种方法。指标：Top-1 = 排第一的截图选对；Top-3 = 正确截图在前三；MRR = 正确截图平均排得多靠前；Loc = 还框对了那一行；P / R = 精确率 / 召回率；F1 = 两者综合；ΔTop-1 = 从 Dataset 1 到 Dataset 2 的变化。原因：第一版规则只覆盖 3 种错误，OCR 还会认错引号，所以只有 14%；BM25 被长得像的窗口骗，43%；Qwen 直接看截图，所以 100% / 90.3%。为什么同时给训练集和测试集：课程要求，而且对比两者能看出有没有死记硬背；训练（200）和测试（72）的分数很接近（Qwen：100 / 100，框 96.0 / 90.3；小网络 96.5 / 94.4），说明学到的是规律。真实截图上 Qwen 仍找对截图 94.5%，但框只有 29%，原因是 OCR：框是用 OCR 读出的那一行文字画的；真实 VS Code 截图里代码有颜色、字小、布局复杂，Tesseract 常常漏掉或把一行切成几段，出错行能被读成完整一行的只有 38.5%（我们的数据是 95.8%）；没有这一行就画不出框，所以下一步要让模型自己画框。小网络的线索是照我们的数据设计的，所以掉到 35%。
**Point:** Fine-tuned Qwen is best because it reads the screenshot itself (100% / 90.3%); train ≈ test, so it learned the pattern instead of memorizing; on real screens it still finds the screenshot (94.5%), but the box drops to 29% because the box comes from OCR, which finds the causing line as a clean row in only 38.5% of real screenshots.
**Say:** All three tables are from our report; each row is a method. Top-1 means the right screenshot is ranked
first, Top-3 within the first three, and MRR how high it ranks on average. Loc means the box is also on the right
line. P and R are precision and recall over all screenshots, and F1 combines them. Top left, Dataset 1: our
first-version rules reach only 14%, because they cover three error types and OCR breaks the quotes they match.
BM25 reaches 43%, because look-alike windows share the same words. Fine-tuned Qwen reaches 100% and 90.3%,
because it reads the screenshot itself. Top right, we show training and test results side by side. The course
asks for both, and the comparison tells us whether a model just memorized its 200 training cases. The scores are
close: Qwen gets 100% on both, and the box 96 versus 90; the reranker 96.5 versus 94.4. So the models learned the
pattern, not the examples. Bottom right, Dataset 2, real screenshots; ΔTop-1 is the change from Dataset 1. Qwen
still finds the right screenshot 94.5% of the time, but the box drops to 29%. The reason is OCR. We draw the box
on the line that OCR reads from the screenshot. Real VS Code screens have colored code, small fonts and busy
layouts, and Tesseract often misses a line or cuts it into pieces: it reads the causing line as one clean row in
only 38.5% of real screenshots, compared with 95.8% on our data. Without that row there is nothing to box, even
when Qwen has found the right screenshot. That is why, next, the model should draw the box itself. Our small
network drops to 35%, because its clues fit our generated data.

## Slide 12 · Results: Small Models on a Laptop · 70 s
**要点：** 流程：服务器上训练 4 个模型 → 压缩成 4 位 → 在 8 GB 的 Mac 上测试。表格：T-1 = 找对截图，Loc = 框对那一行，GB = 4 位后的大小，s/fr. = Mac 上每张截图几秒；Dataset 1 = 我们的测试集，Dataset 2 = 真实截图。结论：选 Qwen3-VL-2B（Mac 上 100 / 90.3，和服务器一样，1.8 GB，2.4 秒/张）；4 位压缩不掉分；SmolVLM 太小，真实截图上接近瞎猜。SmolVLM 的 Mac 列是 "–"：我们在 Mac 上跑过，但 Mac 上的 MLX 工具对 SmolVLM 算出的结果，连不压缩都和服务器对不上，是工具的问题，所以不报告。真实截图只在服务器上测；Mac 上只确认了 Dataset 1 和服务器一致。
**Point:** Qwen3-VL-2B in 4 bits matches the server on an 8 GB MacBook (1.8 GB, 2.4 s per screenshot); models under 1B fail, and SmolVLM's Mac numbers are not reported because the Mac tool does not reproduce it.
**Say:** To run on a laptop, we train four models on a GPU server, compress them to 4 bits, and test them on an
8 GB MacBook. In the table, T-1 is the right screenshot, Loc the right line, GB the file size, and s/fr. the
seconds per screenshot on the Mac. Dataset 1 is our test set, Dataset 2 the real screenshots. Qwen3-VL-2B is our
pick: on the Mac it scores 100 and 90.3, the same as on the server, at 1.8 GB and 2.4 seconds per screenshot. So
4-bit compression keeps the accuracy. The SmolVLM models are too small: on real screenshots they are near random.
We did run them on the Mac, but the Mac tool, MLX, gives different SmolVLM scores from the server even without
compression, so we do not report those numbers. Real screenshots were tested on the server; on the Mac we
checked that the 4-bit models match the server on Dataset 1.

## Slide 13 · Conclusion and Limitations · 50 s
**要点：** 结论：ScreenSense 在用户自己的电脑上找到出错前的那张截图并框出那一行；微调后的 Qwen 在我们的测试集上 100% 找对截图（第一版规则只有 13.9%），真实截图上 94.5%；2B 模型压缩成 4 位（1.8 GB）后在 8 GB 的 Mac 上约 5 秒、和服务器一样准；用户同意后 AI 解释怎么改。局限：框来自 OCR，真实截图上只有 29.1% 框对 → 下一步让模型自己画框；只用生成的数据训练 → 收集少量真实录屏；Mac 上只测了 Dataset 1；2B 模型已经放进 App，但只在示例项目上试过。
**Point:** We find and box the line behind an error on the user's own computer (100% on our test, 94.5% on real screenshots, 5 s on a laptop); the box is limited by OCR.
**Say:** To conclude. ScreenSense finds the earlier screenshot that caused an error and boxes the causing line, on
the user's own computer. Fine-tuned Qwen finds the right screenshot in 100% of our test cases, compared with 13.9%
for our first-version rules, and in 94.5% of real screenshots. A 2B model in 4 bits, 1.8 GB, runs on an 8 GB
MacBook in about five seconds, as accurate as on the server. With the user's consent, AI then explains the fix.
Our main limitation is the box: it comes from OCR, so on real screenshots only 29% of boxes are right; next, the
model should draw the box itself. We trained only on generated data, so we want a few real recordings. We tested
the Mac only on Dataset 1. And the 2B model now runs inside our app, but we checked that only on our sample project.

## Slide 14 · Team and Contributions · 25 s
**要点：** 每人一句：Rishitha 搭建流程、做了第一版 App 界面、录屏时的屏幕截取和 OCR；Lakshmi 搭建了完整的流程并把它做成 App；Jiaxiang 负责找出错原因（第 1 步）：做数据集、训练和测试模型。
**Point:** Who did what.
**Say:** Here is who did what. Rishitha built up the pipeline, the first version of the app interface, and the
screen capture with OCR during recording. Lakshmi built the entire pipeline and finished it as an app. Jiaxiang
worked on finding the cause: building the datasets, and training and testing the models, from the small network to
Qwen and the 4-bit models on the Mac.

## Slide 15 · Thank You · Q&A
**要点：** 结束语，以及几个常见问题的简短回答。
**Point:** Thank the audience and take questions.
**Say:** Thank you. We are happy to take questions.
**Backup answers:**
- Why generated data? It gives exact labels and records nobody's real screen; CodeSCAN checks real screenshots.
- Is 100% overfitting? Train and test scores are close, and on real screenshots it is still 94.5%.
- Why not a cloud model for Step 1? The screen history is private; the 2B model runs on an 8 GB Mac.
- Why is the box weak on real screens? It comes from OCR, which finds the line only 38.5% of the time.
- Where did things run? Training on the GPU server; 4-bit tests on the MacBook; real screenshots on the server.
- What is F1? It combines precision (how few false alarms) and recall (how few misses) over all screenshots.
- Why about 20 s in the app demo, not 5 s? The 5 s assumes the image part is computed while recording; the app
  does not do that yet and loads the model for each request.

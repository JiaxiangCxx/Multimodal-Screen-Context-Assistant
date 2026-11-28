

\# ScreenSense



\### Privacy-First Multimodal Screen Intelligence and Visual Causal Error Localization



!\[Python](https://img.shields.io/badge/Python-3.12-blue)

!\[Platform](https://img.shields.io/badge/Platform-Windows-blue)

!\[Computer Vision](https://img.shields.io/badge/Computer%20Vision-OpenCV-green)

!\[GUI](https://img.shields.io/badge/GUI-PySide6-brightgreen)

!\[AI](https://img.shields.io/badge/AI-Multimodal-purple)

!\[Database](https://img.shields.io/badge/Database-SQLite-lightgrey)

!\[Status](https://img.shields.io/badge/Status-Research%20Prototype-orange)



\## Overview



ScreenSense is a privacy-first multimodal screen intelligence system designed to understand application activity, maintain historical visual memory, retrieve relevant visual evidence, and assist users in identifying potential causes of software and workflow errors.



Unlike conventional screen recorders that simply store recordings, ScreenSense transforms captured application activity into structured and searchable visual information using computer vision, optical character recognition, temporal analysis, historical retrieval, and multimodal AI.



The system is designed to answer not only:



> What is happening on my screen right now?



But also:



> What happened earlier that may have caused my current problem?



ScreenSense retrieves original historical screenshots, identifies relevant regions, and provides evidence-grounded troubleshooting explanations.



\## Application Dashboard



!\[ScreenSense Dashboard](docs/dashboard.jpeg)



\## Motivation



Traditional AI assistants primarily depend on the information explicitly provided by the user. When an error occurs, the user often needs to manually explain previous actions, collect screenshots, identify relevant files, and provide additional context.



However, the actual mistake may have occurred several minutes earlier or during a previous application session.



ScreenSense explores how historical visual memory can help bridge this gap by connecting present problems with relevant past visual evidence.



\## Key Features



\### Privacy-Aware Screen Capture



\- Individual application window selection

\- Explicit user authorization before recording

\- Window and process identity validation

\- Independent recording controls

\- Start, pause, resume, and stop functionality

\- Continuous authorization checks

\- Local storage of captured visual evidence



\### Computer Vision Pipeline



\- Window-specific image acquisition

\- Timestamped screenshot sequences

\- Image decoding and numerical representation

\- Pixel-wise frame comparison

\- Mean absolute difference

\- Changed-pixel percentage

\- Structural Similarity Index (SSIM)

\- Exact duplicate detection

\- Keyframe selection

\- Temporal visual event segmentation

\- Optical Character Recognition

\- Spatial text localization using bounding boxes



\### Persistent Visual Memory



\- Session-based recording organization

\- Original screenshot preservation

\- Structured JSON metadata

\- Keyframe indexing

\- Temporal event indexing

\- OCR text indexing

\- SQLite-based persistent memory

\- On-demand historical OCR caching



\### Historical Evidence Retrieval



\- Current screen evidence extraction

\- Query-adaptive historical search

\- Keyword-based retrieval

\- Fuzzy text matching

\- Candidate relevance ranking

\- User-approved cross-session investigation

\- Retrieval of original historical screenshots



\### Visual Causal Error Localization



\- Identification of potential earlier mistakes

\- Temporal filtering of historical evidence

\- Rule-based causal candidate classification

\- Spatial localization of relevant text

\- Bounding-box highlighting

\- Original screenshot evidence visualization



\### Multimodal AI Assistance



\- Screenshot-based visual understanding

\- OCR-assisted contextual analysis

\- Evidence-grounded troubleshooting

\- Natural language explanations

\- Suggested corrective actions

\- Explicit approval before sharing evidence with AI



\### Interactive Desktop Interface



\- Modern desktop dashboard

\- Floating AI assistant

\- Expandable chat interface

\- Recording management

\- Historical evidence viewer

\- Screenshot zoom and inspection

\- System tray integration



\## System Architecture



!\[ScreenSense System Architecture](docs/architecture.png)



The following diagram summarizes the logical workflow of ScreenSense.



```mermaid

flowchart TD

&#x20;   A\[Application Window Discovery] --> B\[User Authorization]

&#x20;   B --> C\[Windows Graphics Capture]

&#x20;   C --> D\[Timestamped PNG Frames]

&#x20;   D --> E\[Computer Vision Processing]

&#x20;   E --> F\[Frame Similarity Analysis]

&#x20;   F --> G\[Keyframe Selection]

&#x20;   G --> H\[Temporal Event Analysis]

&#x20;   G --> I\[OCR Text Extraction]

&#x20;   H --> J\[Persistent Visual Memory]

&#x20;   I --> J



&#x20;   K\[User Question or Current Error] --> L\[Current Screen Evidence]

&#x20;   L --> M\[Approved Historical Search]

&#x20;   J --> M

&#x20;   M --> N\[Relevant Frame Retrieval]

&#x20;   N --> O\[Causal Candidate Ranking]

&#x20;   O --> P\[Spatial Error Localization]

&#x20;   P --> Q\[Original Evidence Review]

&#x20;   Q --> R{AI Sharing Approved?}

&#x20;   R -->|Yes| S\[Multimodal AI Analysis]

&#x20;   R -->|No| T\[Local Evidence Only]

&#x20;   S --> U\[Evidence-Grounded Explanation]

```



Some processing operations are performed on demand rather than continuously for every captured frame.



\## Computer Vision Implementation



\### 1. Image Acquisition



ScreenSense uses Windows Graphics Capture through a Python capture library to acquire visual information from approved application windows.



The captured screenshots are preserved as timestamped PNG images.



\### 2. Frame Similarity Analysis



Captured images are decoded into NumPy arrays and compared using OpenCV and scikit-image.



The similarity pipeline calculates:



\- Exact pixel equality

\- Absolute pixel differences

\- Mean absolute difference

\- Changed-pixel percentage

\- Structural similarity



These measurements provide information about visual changes between consecutive frames and selected keyframes.



\### 3. Keyframe Selection



The keyframe selection pipeline reduces visual redundancy by identifying duplicate frames and retaining distinct visual states.



The current implementation conservatively preserves distinct frames. Similarity measurements are also recorded for further analysis.



Original screenshots are retained rather than permanently discarded.



\### 4. Temporal Event Analysis



ScreenSense organizes visual states into a temporal timeline, including initial frames, stable visual periods, and visual changes.



This provides a structured representation of observed screen activity over time.



\### 5. Optical Character Recognition



Tesseract OCR converts screenshot content into machine-readable text.



The extracted information supports historical search, error identification, and spatial text localization.



\### 6. Historical Visual Retrieval



The retrieval pipeline searches historical OCR content and ranks relevant screenshots based on the current error or user question.



The system combines textual relevance with temporal information to identify useful historical evidence.



\### 7. Visual Causal Error Localization



ScreenSense attempts to identify historical visual evidence associated with a current problem.



Relevant text regions are localized using OCR bounding boxes and highlighted on the original screenshot.



The system identifies potential causal candidates rather than mathematically proving causality.



\## Technology Stack



| Component | Technology |

|---|---|

| Programming Language | Python 3.12 |

| Operating System | Microsoft Windows |

| Desktop Interface | PySide6 / Qt |

| Screen Capture | Windows Graphics Capture |

| Windows Integration | WinRT, Windows API, Direct3D 11 |

| Image Processing | OpenCV |

| Numerical Computing | NumPy |

| Structural Similarity | scikit-image |

| Text Recognition | Tesseract OCR |

| Persistent Storage | SQLite |

| Structured Metadata | JSON |

| Video Export | FFmpeg |

| Concurrency | Python Threading, QThread |

| Multimodal AI | OpenAI API |

| Version Control | Git |



\## Project Structure



```text

ScreenSense/

|

|-- docs/

|   |-- architecture.png

|   `-- dashboard.jpeg

|

|-- src/

|   |-- screensense\_app.py

|   |-- floating\_assistant.py

|   |-- window\_discovery.py

|   |-- process\_identity.py

|   |-- approval\_manager.py

|   |-- single\_frame\_capture.py

|   |-- continuous\_capture.py

|   |-- recording\_library.py

|   |-- frame\_filter.py

|   |-- frame\_similarity.py

|   |-- keyframe\_selector.py

|   |-- keyframe\_index.py

|   |-- temporal\_events.py

|   |-- ocr\_engine.py

|   |-- intelligence\_pipeline.py

|   |-- historical\_retrieval.py

|   |-- live\_evidence.py

|   |-- causal\_retrieval.py

|   |-- causal\_reasoning.py

|   |-- causal\_memory.py

|   |-- causal\_ui.py

|   |-- ai\_consent\_dialog.py

|   |-- ai\_request.py

|   |

|   |-- database/

|   |   |-- memory\_db.py

|   |   `-- session\_indexer.py

|   |

|   |-- workflow/

|   |   `-- multi\_window\_coordinator.py

|   |

|   `-- Testing\_application/

|       `-- StudentAnalytics/

|

|-- scripts/

|-- tests/

|-- requirements.txt

|-- .gitignore

`-- README.md

```



Runtime recordings, captures, logs, databases, local configuration, and virtual environments are intentionally excluded from version control.



\## Installation and Setup



\### System Requirements



\- Windows 10 or Windows 11 with Windows Graphics Capture support

\- Python 3.12, preferably 64-bit

\- Git

\- Tesseract OCR

\- FFmpeg for video export

\- Internet access for dependency installation and optional AI functionality

\- OpenAI API key for multimodal AI assistance



The application has been developed and tested in a Windows environment. Compatibility with Linux and macOS is not currently supported.



\### Step 1: Clone the Repository



Copy the HTTPS clone URL from the GitHub repository's Code menu.



```powershell

git clone <repository-url>

cd ScreenSense

```



Replace `<repository-url>` with the actual repository URL.



\### Step 2: Create a Virtual Environment



```powershell

py -3.12 -m venv .venv

```



Activate the virtual environment:



```powershell

.\\.venv\\Scripts\\Activate.ps1

```



If PowerShell blocks script execution, use the virtual environment's Python executable directly instead of changing system-wide security settings.



\### Step 3: Install Python Dependencies



```powershell

python -m pip install --upgrade pip

python -m pip install -r requirements.txt

python -m pip check

```



The requirements file preserves the package versions from the development environment.



\### Step 4: Install Tesseract OCR



Install a Windows distribution of Tesseract OCR.



Installation information:



https://github.com/tesseract-ocr/tessdoc



The standard Windows installation location is:



```text

C:\\Program Files\\Tesseract-OCR\\tesseract.exe

```



Add the Tesseract installation directory to the Windows PATH environment variable.



Open a new terminal and verify:



```powershell

tesseract --version

tesseract --list-langs

```



Ensure that English language data (`eng`) is installed.



\### Step 5: Install FFmpeg



Download a Windows FFmpeg build:



https://ffmpeg.org/download.html



Extract the downloaded package and add its `bin` directory to the Windows PATH environment variable.



Open a new terminal and verify:



```powershell

ffmpeg -version

```



FFmpeg is used for optional recording-to-video export.



\### Step 6: Configure OpenAI API Access



An OpenAI API key is required for cloud-based multimodal AI functionality.



API keys can be managed at:



https://platform.openai.com/api-keys



Set the API key for the current PowerShell session using a masked prompt:



```powershell

$secureKey = Read-Host "Enter your OpenAI API key" -AsSecureString

$env:OPENAI\_API\_KEY = \[System.Net.NetworkCredential]::new("", $secureKey).Password

Remove-Variable secureKey

```



Never commit API keys to GitHub or expose them in screenshots, recordings, logs, or source code.



API usage may incur charges independently of a ChatGPT subscription.



Local recording and visual processing do not require an OpenAI API request.



\### Step 7: Launch ScreenSense



From the project root, with the virtual environment activated:



```powershell

python -m src.screensense\_app

```



Alternatively, without activating the virtual environment:



```powershell

.\\.venv\\Scripts\\python.exe -m src.screensense\_app

```



The ScreenSense dashboard and floating assistant should launch.



\## How to Use ScreenSense



1\. Launch the application.

2\. Discover available application windows.

3\. Select the windows you want to record.

4\. Explicitly approve the selected windows.

5\. Start recording.

6\. Continue your normal application workflow.

7\. Use the floating assistant when you encounter a problem.

8\. Select the historical mistake investigation option.

9\. Approve the historical sessions to be searched, when prompted.

10\. Review the retrieved visual evidence.

11\. Approve evidence sharing if AI analysis is required.

12\. Review the explanation and highlighted historical screenshot.



\## Demonstration: Finding an Earlier Configuration Error



ScreenSense includes a sample StudentAnalytics application for demonstrating historical visual error localization.



Navigate to:



```powershell

cd src\\Testing\_application\\StudentAnalytics

```



The application contains a dataset named:



```text

students.csv

```



For the demonstration, open `config.py` and intentionally configure an incorrect filename:



```python

DATA\_FILE = "student.csv"

```



Start ScreenSense recording before editing or displaying the configuration.



Run the sample application:



```powershell

python main.py

```



The incorrect filename should produce a FileNotFoundError.



The user can then request ScreenSense to find the earlier mistake.



ScreenSense attempts to:



1\. Extract the current error information.

2\. Identify relevant keywords.

3\. Search approved historical screenshots.

4\. Rank potential causal evidence.

5\. Retrieve the original configuration screenshot.

6\. Highlight the relevant filename.

7\. Generate a troubleshooting explanation after approval.



The correction is:



```python

DATA\_FILE = "students.csv"

```



This demonstration illustrates how historical visual evidence can support troubleshooting beyond the current screen.



\## Generated Runtime Data



During recording and visual processing, ScreenSense generates session-specific data.



```text

recordings/

`-- session\_<unique\_id>/

&#x20;   |-- frames/

&#x20;   |   |-- frame\_000001.png

&#x20;   |   |-- frame\_000002.png

&#x20;   |   `-- ...

&#x20;   |-- metadata.json

&#x20;   |-- keyframe\_index.json

&#x20;   |-- temporal\_events.json

&#x20;   |-- ocr\_index.json

&#x20;   `-- causal\_memory.sqlite3



memory/

`-- screensense.db

```



The exact files generated depend on the operations performed.



| Generated File | Purpose |

|---|---|

| PNG frames | Original visual evidence |

| metadata.json | Recording information and timestamps |

| keyframe\_index.json | Keyframe decisions and similarity measurements |

| temporal\_events.json | Structured visual event timeline |

| ocr\_index.json | Recognized text and frame references |

| causal\_memory.sqlite3 | On-demand historical OCR cache |

| screensense.db | Persistent recording and frame index |



These files are excluded from GitHub to protect user privacy.



\## Privacy and Security



Privacy is a central design consideration of ScreenSense.



The current implementation includes:



\- Explicit window selection and recording authorization

\- Window and process identity validation

\- Local storage of original screenshots

\- Recording lifecycle controls

\- Historical search scope approval

\- Evidence review before AI analysis

\- Explicit approval before external evidence sharing

\- Environment-variable-based API key configuration

\- Exclusion of private runtime data from version control



Users should avoid recording applications containing passwords, payment information, API keys, confidential documents, or other sensitive content.



Local screenshots and OCR databases should be treated as sensitive data.



The current prototype does not provide comprehensive automatic sensitive-content masking or independent encryption of all local visual memory.



\## Research Directions



ScreenSense explores several research directions at the intersection of computer vision, multimodal AI, human-computer interaction, and visual analytics.



| Research Direction | Description |

|---|---|

| Visual Causal Error Localization | Identifying historical visual evidence associated with current errors |

| Query-Adaptive Historical Retrieval | Retrieving relevant screenshots based on user questions |

| Multimodal Temporal Event Graphs | Connecting visual events and future multimodal observations |

| Evidence-Grounded Explanations | Supporting AI explanations using original visual evidence |

| Hierarchical Long-Term Visual Memory | Organizing historical screen information efficiently |

| GUI Error Diagnosis Benchmark | Evaluating retrieval, localization, and troubleshooting performance |



These represent ongoing research objectives. Not all research directions are fully implemented or experimentally validated in the current prototype.



\## Current Limitations



\- Currently designed for Windows.

\- OCR accuracy depends on screenshot quality, font size, contrast, and application layout.

\- Historical retrieval currently relies primarily on OCR and rule-based relevance matching.

\- Causal candidates do not constitute proof of causality.

\- Continuous screenshot recording may consume significant storage.

\- Protected or unavailable application windows may not be captured successfully.

\- Cloud-based AI assistance requires internet access and valid API credentials.

\- Comprehensive cross-device installation and performance validation remain ongoing.

\- Full multimodal temporal event graphs, including audio, are future research objectives.



\## Future Enhancements



\- Semantic visual retrieval using learned embeddings

\- Hybrid lexical and semantic search

\- Advanced temporal event understanding

\- Multimodal temporal event graphs

\- Audio and screen context integration

\- Automatic sensitive-content detection and masking

\- Encrypted visual memory

\- Configurable data retention policies

\- Improved causal reasoning

\- Local vision-language model integration

\- Benchmark development and quantitative evaluation



\## Testing



The repository includes tests for several core components, including:



\- Window authorization

\- Process identity validation

\- Screen capture

\- Recording management

\- Frame loading

\- Image similarity

\- Keyframe selection

\- Database indexing

\- Multi-window coordination



To discover and execute unittest-compatible tests:



```powershell

python -m unittest discover -s tests -v

```



Some integration tests may require active Windows applications, existing recording data, or specific local setup.



\## Project Status



ScreenSense is an actively developed research-oriented working prototype.



The project focuses on combining classical computer vision, persistent visual memory, historical evidence retrieval, and multimodal AI to support context-aware troubleshooting.



\## Author



\*\*Lakshmi Deepak Chidagam\*\*



M.S. in Computer Science  

University of North Carolina at Charlotte



Research Interests:



Computer Vision, Multimodal AI, Visual Analytics, Intelligent Systems, and Software Engineering.



\## Acknowledgments



ScreenSense builds upon open-source technologies including Python, OpenCV, NumPy, scikit-image, Qt, Tesseract OCR, SQLite, FFmpeg, and Windows Capture.



Multimodal AI functionality is supported through the OpenAI API.




# LeetSync

LeetSync is a Python desktop application that automatically syncs LeetCode solutions to a GitHub repository.

## Folder Structure
- `assets/`: Static assets (images, icons, etc.)
- `config/`: Configuration files and settings
- `core/`: Core business logic (Git, LeetCode fetching)
- `database/`: SQLite database models and queries
- `models/`: Data classes representing entities
- `ui/`: Reusable UI components
- `views/`: Main windows and screens

## Setup Instructions

1. **Activate the Environment**:
   ```bash
   conda activate ./venv
   ```

2. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

## Running the Application

Before running, ensure the conda environment is active.
```bash
conda activate ./venv
python app.py
```

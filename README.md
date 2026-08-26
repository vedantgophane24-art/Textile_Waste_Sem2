# ♻️ EcoTextile: AI-Powered Circular Economy Platform

[![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)]()
[![Flask](https://img.shields.io/badge/Flask-000000?style=for-the-badge&logo=flask&logoColor=white)]()
[![Supabase](https://img.shields.io/badge/Supabase-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)]()
[![Hugging Face](https://img.shields.io/badge/%F0%9F%A4%97_Hugging_Face-FFD21E?style=for-the-badge&color=FFD21E)]()


## 📌 Project Overview
EcoTextile is a full-stack, AI-integrated web platform designed to tackle the global textile waste crisis. By leveraging Computer Vision, the application automatically grades donated textiles and intelligently routes them to appropriate stakeholders (NGOs for wearable items, or Industrial Recyclers for raw fabrics). 

Beyond waste management, the platform features a fully integrated **Dual-Storefront E-Commerce Engine**, allowing centers to monetize upcycled and thrifted garments, thereby creating a financially viable closed-loop circular economy.

## ✨ Key Features

* **AI-Driven ABC Grading Pipeline:** 
  Utilizes the Hugging Face Vision Transformer (`google/vit-base-patch16-224`) to analyze uploaded garment photos, predict the textile type, and automatically categorize it into one of three grades (Wearable, Recyclable, or Factory Waste).
* **Smart Routing & Split-Inventory:** 
  Automatically overrides user drop-off selections if an item is flagged as strictly recyclable, securely redirecting it to specialized recycling facilities without user friction.
* **Dual E-Commerce Storefronts:** 
  Includes two distinct public marketplaces: a **Premium Thrift Store** (curated by NGOs) and an **Upcycled Eco-Store** (managed by recyclers for transformed goods).
* **Cloud Storage & RLS Security:** 
  Integrates Supabase Storage buckets to compress and securely host user-generated images, protected by strict Row-Level Security (RLS) policies.
* **Role-Based Access Control (RBAC):** 
  Distinct dashboards and workflows for standard Donors, NGO Admins, and Recycling Plant Admins.

## 🏗️ System Architecture

1. **Frontend:** HTML5, CSS3, Jinja2 Templating
2. **Backend:** Python / Flask
3. **Database:** PostgreSQL (via Supabase)
4. **Machine Learning:** Hugging Face Inference API
5. **Deployment:** Render (Automated CI/CD via GitHub)

## 🚀 Local Installation & Setup

Want to run this project locally? Follow these steps:

**1. Clone the repository**
```bash
git clone [https://github.com/](https://github.com/)<your-username>/<your-repo-name>.git
cd <your-repo-name>

python -m venv venv
create .env and put keys (.env is in gitignore)
venv\Scripts\activate
pip install -r requirements.txt
python app.py


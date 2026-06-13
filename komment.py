import json
import pandas as pd
from yt_dlp import YoutubeDL
from transformers import pipeline

# 1. LINK VIDEO YOUTUBE INDONESIA VS MOZAMBIQUE
video_url = "https://youtu.be/c0jEgOi6HEM?si=Nm2RJUzPeTI-yAcN"

print("=== 1. Mengambil Komentar YouTube ===")
# Konfigurasi yt-dlp untuk mengambil komentar saja
ydl_opts = {
    'getcomments': True,
    'skip_download': True,
    'extract_flat': True,
}

comments_list = []

with YoutubeDL(ydl_opts) as ydl:
    try:
        info = ydl.extract_info(video_url, download=False)
        # Mengambil data komentar dari hasil ekstrak
        if 'comments' in info:
            for comment in info['comments']:
                comments_list.append({
                    'User': comment.get('author'),
                    'Komentar': comment.get('text')
                })
        print(f"Berhasil mengambil {len(comments_list)} komentar.")
    except Exception as e:
        print(f"Gagal mengambil komentar: {e}")

# Jika komentar kosong atau dinonaktifkan
if not comments_list:
    print("Tidak ada komentar yang bisa diambil. Program dihentikan.")
    exit()

# Ubah ke Dataframe Pandas agar rapi
df = pd.DataFrame(comments_list)

print("\n=== 2. Memuat Model NLP (IndoBERT Sentiment) ===")
# Menggunakan model IndoBERT yang sudah di-fine-tune untuk analisis sentimen Bahasa Indonesia
# Label biasanya: LABEL_0 (Negatif/Kontra), LABEL_1 (Netral), LABEL_2 (Positif/Pro)
pretrained_model = "wongbanyumas/indobert-sentiment-analysis"
nlp_sentiment = pipeline("sentiment-analysis", model=pretrained_model, tokenizer=pretrained_model)

# Pemetaan label agar mudah dibaca
label_mapping = {
    'LABEL_0': 'Kontra (Negatif)',
    'LABEL_1': 'Netral',
    'LABEL_2': 'Pro (Positif)'
}

print("\n=== 3. Menganalisis Sentimen Komentar ===")
sentimen_hasil = []

for text in df['Komentar']:
    # Potong teks jika terlalu panjang (maksimal 512 karakter untuk BERT)
    truncated_text = text[:512]
    try:
        result = nlp_sentiment(truncated_text)[0]
        label_mentah = result['label']
        label_bersih = label_mapping.get(label_mentah, "Tidak Diketahui")
    except:
        label_bersih = "Netral" # Default jika terjadi error pembacaan karakter emoti/bahasa keras
        
    sentimen_hasil.append(label_bersih)

# Masukkan hasil analisis ke dalam DataFrame
df['Analisis Sentimen'] = sentimen_hasil

print("\n=== 4. Hasil Rekapitulasi Analisis ===")
# Menghitung total pro, kontra, dan netral
rekap_sentimen = df['Analisis Sentimen'].value_counts()
print(rekap_sentimen.to_string())

# 5. Menyimpan Hasil ke File Excel
output_filename = "hasil_analisis_komentar_timnas.xlsx"
df.to_excel(output_filename, index=False)
print(f"\n[SUKSES] Detail data per user telah disimpan ke dalam file: '{output_filename}'")
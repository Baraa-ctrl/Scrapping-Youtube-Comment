import pandas as pd
from yt_dlp import YoutubeDL

video_url = "https://youtu.be/ivkTlH_64Us?si=a5iH1552V9CiFm2U"

print("=== 1. Mengambil Komentar YouTube ===")
ydl_opts = {
    'getcomments': True,
    'skip_download': True,
    'extract_flat': True,
}

comments_list = []

with YoutubeDL(ydl_opts) as ydl:
    try:
        info = ydl.extract_info(video_url, download=False)
        if 'comments' in info:
            for comment in info['comments']:
                comments_list.append({
                    'User': comment.get('author'),
                    'Komentar': comment.get('text')
                })
        print(f"Berhasil mengambil {len(comments_list)} komentar.")
    except Exception as e:
        print(f"Gagal mengambil komentar: {e}")

if not comments_list:
    print("Tidak ada komentar yang bisa diambil. Program dihentikan.")
    exit()

df = pd.DataFrame(comments_list)

print("\n=== 2. Menganalisis Sentimen ===")

kata_pro = [
    'menyala', 'mantap', 'bagus', 'menang', 'gokil', 'keren', 'top', 'gg', 'ggwp',
    'paes', 'kelas', 'king', 'natan', 'kevin', 'diks', 'hertman', 'herdman', 'timnas',
    'garuda', 'jos', 'gool', 'gol', 'sikat', 'apik', 'idola', 'luar biasa', 'semangat', 'bangga'
]

kata_kontra = [
    'kecewa', 'jelek', 'lemah', 'kalah', 'buruk', 'rugi', 'wasit', 'blunder', 'mis',
    'lelet', 'lambat', 'parah', 'gagal', 'kurang', 'sapu', 'tidak sempurna', 'bahaya',
    'kocar', 'kacir', 'emosi', 'payah', 'goblok', 'tolol', 'bego', 'ampun', 'hancur'
]

# Fungsi untuk mengecek setiap kalimat komentar
def hitung_sentimen(teks):
    if not teks:
        return "Netral"
    
    teks_lower = str(teks).lower()    
    skor_pro = sum(1 for kata in kata_pro if kata in teks_lower)
    skor_kontra = sum(1 for kata in kata_kontra if kata in teks_lower)
    
    if skor_pro > skor_kontra:
        return "Pro (Positif)"
    elif skor_kontra > skor_pro:
        return "Kontra (Negatif)"
    else:
        return "Netral"

df['Analisis Sentimen'] = df['Komentar'].apply(hitung_sentimen)

print("\n=== 3. Hasil & Persentase Analisis ===")
rekap_sentimen = df['Analisis Sentimen'].value_counts()
total_komentar = len(df)

print(f"Total Komentar yang Dianalisis: {total_komentar}")
print("-" * 45)

for sentimen, jumlah in rekap_sentimen.items():
    persentase = (jumlah / total_komentar) * 100
    print(f"{sentimen:<18}: {jumlah:<4} komentar ({persentase:.2f}%)")

print("-" * 45)

output_filename = "hasil_analisis_komentar_timnas.xlsx"
df.to_excel(output_filename, index=False)
print(f"\n[SUKSES] Detail data per user telah disimpan ke dalam file: '{output_filename}'")

from flask import Flask, request, jsonify, render_template
import pandas as pd
from yt_dlp import YoutubeDL
from wordcloud import WordCloud
import matplotlib
matplotlib.use('Agg') # Necessary for Flask
import matplotlib.pyplot as plt
import io
import base64
import re
from collections import Counter

app = Flask(__name__)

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

stopwords = set([
    'di', 'ke', 'dari', 'yang', 'dan', 'atau', 'untuk', 'dengan', 'ada', 'itu', 'ini', 'aku', 'saya', 'dia', 'kita',
    'mereka', 'karena', 'jika', 'bisa', 'akan', 'sudah', 'juga', 'dalam', 'tidak', 'ya', 'aja', 'sih', 'kan', 'yg', 
    'nya', 'di', 'ada', 'buat', 'kok', 'di', 'ke', 'dari', 'pada', 'dalam', 'yaitu', 'yakni', 'adalah', 'ialah',
    'bahwa', 'dan', 'serta', 'lagi', 'pun', 'lalu', 'kemudian', 'tetapi', 'melainkan', 'namun', 'atau', 'maupun',
    'bahkan', 'malah', 'lagipula', 'karena', 'sebab', 'sehingga', 'sampai', 'maka'
])

def hitung_sentimen(teks):
    if not teks:
        return "Netral"
    teks_lower = str(teks).lower()    
    skor_pro = sum(1 for kata in kata_pro if kata in teks_lower)
    skor_kontra = sum(1 for kata in kata_kontra if kata in teks_lower)
    
    if skor_pro > skor_kontra:
        return "Positif"
    elif skor_kontra > skor_pro:
        return "Negatif"
    else:
        return "Netral"

def generate_wordcloud(text, colormap):
    if not text.strip():
        return None
    wordcloud = WordCloud(width=600, height=300, background_color='#f7f9fb', colormap=colormap, stopwords=stopwords).generate(text)
    img = io.BytesIO()
    plt.figure(figsize=(6, 3))
    plt.imshow(wordcloud, interpolation='bilinear')
    plt.axis("off")
    plt.tight_layout(pad=0)
    plt.savefig(img, format='png', bbox_inches='tight', facecolor='#f7f9fb')
    plt.close()
    img.seek(0)
    return base64.b64encode(img.getvalue()).decode()

def get_top_words(text_series, top_n=10):
    all_words = []
    for text in text_series:
        if not text:
            continue
        words = re.findall(r'\w+', str(text).lower())
        words = [w for w in words if w not in stopwords and len(w) > 2]
        all_words.extend(words)
    counter = Counter(all_words)
    return counter.most_common(top_n)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/analyze', methods=['POST'])
def analyze():
    data = request.json
    url = data.get('url')
    if not url:
        return jsonify({'error': 'URL is required'}), 400

    ydl_opts = {
        'getcomments': True,
        'skip_download': True,
        'extract_flat': True,
    }
    
    comments_list = []
    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if 'comments' in info:
                for comment in info['comments']:
                    comments_list.append({
                        'Komentar': comment.get('text', '')
                    })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    if not comments_list:
        return jsonify({'error': 'No comments found'}), 404

    df = pd.DataFrame(comments_list)
    df['Analisis Sentimen'] = df['Komentar'].apply(hitung_sentimen)

    counts = df['Analisis Sentimen'].value_counts()
    total = len(df)
    
    pos_count = int(counts.get('Positif', 0))
    neg_count = int(counts.get('Negatif', 0))
    neu_count = int(counts.get('Netral', 0))
    
    pos_text = " ".join(df[df['Analisis Sentimen'] == 'Positif']['Komentar'].astype(str))
    neg_text = " ".join(df[df['Analisis Sentimen'] == 'Negatif']['Komentar'].astype(str))
    
    pos_wc = generate_wordcloud(pos_text, 'Greens') if pos_text.strip() else None
    neg_wc = generate_wordcloud(neg_text, 'Reds') if neg_text.strip() else None
    
    top_words = get_top_words(df['Komentar'])
    top_words_max = top_words[0][1] if top_words else 1

    return jsonify({
        'total': total,
        'positive': pos_count,
        'negative': neg_count,
        'neutral': neu_count,
        'pos_wc': pos_wc,
        'neg_wc': neg_wc,
        'top_words': [{'word': w.capitalize(), 'count': c, 'percentage': (c/top_words_max)*100} for w, c in top_words]
    })

if __name__ == '__main__':
    app.run(debug=True, port=5000)

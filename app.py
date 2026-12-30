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
from transformers import pipeline

app = Flask(__name__)

# Initialize the HuggingFace Pipeline globally so it's loaded only once
print("Loading IndoBERT Sentiment Model. This might take a while...")
sentiment_pipeline = pipeline(
    "text-classification", 
    model="mdhugol/indonesia-bert-sentiment-classification",
    truncation=True,
    max_length=512
)
print("Model loaded successfully!")

stopwords = set([
    'di', 'ke', 'dari', 'yang', 'dan', 'atau', 'untuk', 'dengan', 'ada', 'itu', 'ini', 'aku', 'saya', 'dia', 'kita',
    'mereka', 'karena', 'jika', 'bisa', 'akan', 'sudah', 'juga', 'dalam', 'tidak', 'ya', 'aja', 'sih', 'kan', 'yg', 
    'nya', 'di', 'ada', 'buat', 'kok', 'di', 'ke', 'dari', 'pada', 'dalam', 'yaitu', 'yakni', 'adalah', 'ialah',
    'bahwa', 'dan', 'serta', 'lagi', 'pun', 'lalu', 'kemudian', 'tetapi', 'melainkan', 'namun', 'atau', 'maupun',
    'bahkan', 'malah', 'lagipula', 'karena', 'sebab', 'sehingga', 'sampai', 'maka'
])

def map_label(label):
    label = str(label).lower()
    if 'pos' in label or label == 'label_2': 
        return 'Positif'
    elif 'neg' in label or label == 'label_0': 
        return 'Negatif'
    else: 
        return 'Netral'

def hitung_sentimen_batch(teks_list):
    # Filter empty texts
    valid_texts = [str(t) if str(t).strip() else "Kosong" for t in teks_list]
    
    # Process using HuggingFace pipeline in batch (faster)
    try:
        results = sentiment_pipeline(valid_texts)
        # map to Positif/Netral/Negatif
        return [map_label(res['label']) for res in results]
    except Exception as e:
        print(f"Model Error: {e}")
        return ["Netral"] * len(teks_list)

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
                # Limit to top 100 comments to avoid long inference time
                for comment in info['comments'][:100]:
                    comments_list.append({
                        'Komentar': comment.get('text', '')
                    })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    if not comments_list:
        return jsonify({'error': 'No comments found'}), 404

    df = pd.DataFrame(comments_list)
    
    # Run sentiment analysis on all comments at once
    df['Analisis Sentimen'] = hitung_sentimen_batch(df['Komentar'].tolist())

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

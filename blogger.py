import requests
from bs4 import BeautifulSoup
from deep_translator import GoogleTranslator
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
import os
import pickle
import schedule
import time
import logging
from urllib.parse import urljoin

# Configurações
SCOPES = ['https://www.googleapis.com/auth/blogger']
CREDENTIALS_FILE = 'credentials.json'
TOKEN_FILE = 'token.pickle'
BLOG_ID = '9123256613775477102'  # Substitua pelo ID do seu blog
CATEGORIAS = ['Notícias', 'Traduzido']  # Categorias (labels) para o post
EXCLUDE_LOGO_KEYWORDS = ['logo', 'header', 'brand', 'footer', 'icon']  # Palavras-chave para filtrar logos
SITE_URL = 'https://www.wrestlingnewssource.com/'  # Substitua pela URL da página principal do site
CHECK_INTERVAL_MINUTES = 1  # Intervalo de verificação (em minutos)
PROCESSED_URLS_FILE = 'processed_urls.txt'  # Arquivo para rastrear URLs processadas

# Configurar logging
logging.basicConfig(filename='blogger_script.log', level=logging.INFO, 
                    format='%(asctime)s - %(levelname)s - %(message)s')

def load_processed_urls():
    """Carrega URLs já processadas do arquivo."""
    if os.path.exists(PROCESSED_URLS_FILE):
        with open(PROCESSED_URLS_FILE, 'r') as f:
            return set(f.read().splitlines())
    return set()

def save_processed_url(url):
    """Salva uma URL processada no arquivo."""
    with open(PROCESSED_URLS_FILE, 'a') as f:
        f.write(url + '\n')

def get_credentials():
    """Obtém credenciais da API do Blogger."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, 'rb') as token:
            creds = pickle.load(token)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, 'wb') as token:
            pickle.dump(creds, token)
    return creds

def scrape_article_urls(base_url):
    """Extrai URLs de artigos da página principal."""
    try:
        response = requests.get(base_url, timeout=10)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Ajuste o seletor conforme a estrutura do site (exemplo genérico)
        article_links = soup.find_all('a', href=True)
        urls = set()
        for link in article_links:
            href = link['href']
            # Converte URLs relativas para absolutas
            full_url = urljoin(base_url, href)
            # Filtra apenas URLs que parecem ser artigos (ajuste conforme necessário)
            if '/article/' in full_url or '/news/' in full_url:  # Exemplo de filtro
                urls.add(full_url)
        return urls
    except Exception as e:
        logging.error(f"Erro ao extrair URLs de {base_url}: {str(e)}")
        return set()

def scrape_article(url):
    """Faz scraping de um artigo individual."""
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Ajuste esses seletores conforme o site
        title = soup.find('h1').text.strip() if soup.find('h1') else 'Título não encontrado'
        content_elements = soup.find_all('p')  # Assume parágrafos
        content = ' '.join([p.text.strip() for p in content_elements])
        
        # Filtra imagens, excluindo possíveis logos
        images = [
            img['src'] for img in soup.find_all('img') 
            if 'src' in img.attrs and not any(keyword in img['src'].lower() for keyword in EXCLUDE_LOGO_KEYWORDS)
        ]
        
        return title, content, images
    except Exception as e:
        logging.error(f"Erro ao fazer scraping de {url}: {str(e)}")
        return None, None, None

def translate_text(text, dest='pt'):
    """Traduz texto para o português."""
    try:
        translator = GoogleTranslator(source='auto', target=dest)
        translated = translator.translate(text)
        return translated
    except Exception as e:
        logging.error(f"Erro ao traduzir texto: {str(e)}")
        return text  # Retorna texto original em caso de erro

def build_html_content(translated_content, images):
    """Constrói o conteúdo HTML com imagens acima do texto."""
    html = ''
    for img_url in images:
        html += f'<img src="{img_url}" alt="Imagem da notícia" style="max-width:100%;height:auto;"><br>'
    html += f'<p>{translated_content}</p>'
    return html

def post_to_blogger(title, content, labels):
    """Publica no Blogger."""
    try:
        creds = get_credentials()
        service = build('blogger', 'v3', credentials=creds)
        
        post_body = {
            'kind': 'blogger#post',
            'title': title,
            'content': content,
            'labels': labels
        }
        
        request = service.posts().insert(blogId=BLOG_ID, body=post_body, isDraft=False)
        response = request.execute()
        logging.info(f"Post publicado: {response['url']}")
        return response
    except Exception as e:
        logging.error(f"Erro ao publicar no Blogger: {str(e)}")
        return None

def process_articles():
    """Processa todas as notícias do site."""
    processed_urls = load_processed_urls()
    article_urls = scrape_article_urls(SITE_URL)
    
    for url in article_urls:
        if url in processed_urls:
            logging.info(f"URL já processada: {url}")
            continue
        
        logging.info(f"Processando artigo: {url}")
        title, content, images = scrape_article(url)
        
        if title and content:  # Verifica se o scraping foi bem-sucedido
            translated_title = translate_text(title)
            translated_content = translate_text(content)
            html_content = build_html_content(translated_content, images)
            
            response = post_to_blogger(translated_title, html_content, CATEGORIAS)
            if response:
                save_processed_url(url)
                logging.info(f"Artigo publicado com sucesso: {url}")
            else:
                logging.warning(f"Falha ao publicar artigo: {url}")
        else:
            logging.warning(f"Não foi possível extrair conteúdo de: {url}")
        
        # Pausa para evitar sobrecarga no servidor ou na API
        time.sleep(2)

def main():
    """Função principal para agendamento."""
    logging.info("Iniciando script de scraping e publicação.")
    schedule.every(CHECK_INTERVAL_MINUTES).minutes.do(process_articles)
    
    while True:
        schedule.run_pending()
        time.sleep(60)  # Verifica a cada minuto se há tarefas agendadas

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        logging.info("Script interrompido pelo usuário.")
    except Exception as e:
        logging.error(f"Erro inesperado no script: {str(e)}")
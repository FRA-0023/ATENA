document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('chat-form');
    const input = document.getElementById('user-input');
    const chatContainer = document.getElementById('chat-container');
    const sendBtn = document.getElementById('send-btn');

    // Auto-resize textarea
    input.addEventListener('input', function() {
        this.style.height = 'auto';
        this.style.height = (this.scrollHeight) + 'px';
        if (this.value.trim() === '') {
            sendBtn.disabled = true;
        } else {
            sendBtn.disabled = false;
        }
    });

    // Invia con Invio (Shift+Invio per a capo)
    input.addEventListener('keydown', function(e) {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            if (this.value.trim() !== '') {
                form.dispatchEvent(new Event('submit'));
            }
        }
    });

    function escapeHtml(str) {
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function sanitizeHtml(dirtyHtml) {
        const doc = new DOMParser().parseFromString(dirtyHtml, 'text/html');
        doc.querySelectorAll('script, iframe, object, embed, link, style').forEach((el) => el.remove());
        doc.querySelectorAll('*').forEach((el) => {
            for (const attr of Array.from(el.attributes)) {
                const name = attr.name.toLowerCase();
                const val = attr.value.trim().toLowerCase();
                if (name.startsWith('on') || ((name === 'href' || name === 'src') && val.startsWith('javascript:'))) {
                    el.removeAttribute(attr.name);
                }
            }
        });
        return doc.body.innerHTML;
    }

    // Parsifica il testo Markdown e trasforma i [[Wikilink]] in span stilizzati
    function parseContent(text) {
        // 1. Convertiamo il markdown standard in HTML sanitizzato
        let html = sanitizeHtml(marked.parse(text));
        
        // 2. Troviamo e convertiamo i Wikilinks stile Obsidian: [[Nota]]
        html = html.replace(/\[\[(.*?)\]\]/g, (match, noteName) => {
            const cleanName = noteName.trim();
            const encodedName = encodeURIComponent(cleanName);
            const safeLabel = escapeHtml(cleanName);
            return `<a href="obsidian://open?file=${encodedName}" class="wikilink" title="Apri in Obsidian" target="_blank" rel="noopener noreferrer">${safeLabel}</a>`;
        });
        
        return html;
    }

    function addMessage(text, role) {
        const msgDiv = document.createElement('div');
        msgDiv.className = `message ${role}`;
        
        const contentDiv = document.createElement('div');
        contentDiv.className = 'message-content';
        
        if (role === 'user') {
            // Evita HTML injection dal text dell'utente
            contentDiv.textContent = text;
        } else {
            contentDiv.innerHTML = parseContent(text);
            // Applica l'highlighting ai blocchi di codice se presenti
            contentDiv.querySelectorAll('pre code').forEach((block) => {
                hljs.highlightElement(block);
            });
        }
        
        msgDiv.appendChild(contentDiv);

        if (role === 'assistant' && text !== 'Ciao. Sono ATENA. Accedo in tempo reale al tuo Vault Obsidian. <br>Di cosa vogliamo discutere oggi?') {
            const actionsDiv = document.createElement('div');
            actionsDiv.className = 'message-actions';
            
            const saveBtn = document.createElement('button');
            saveBtn.className = 'action-btn';
            saveBtn.innerHTML = '💾 Salva nel Vault';
            saveBtn.title = 'Salva questa sintesi nel Vault Obsidian come nota UCM';
            
            saveBtn.addEventListener('click', async () => {
                saveBtn.disabled = true;
                saveBtn.innerHTML = '⏳ Salvataggio...';
                
                // Estrae un titolo di riferimento
                const rawFirstLine = text.replace(/^#+\s*/, '').split('\n')[0].trim();
                const noteTitle = rawFirstLine.length > 50 ? rawFirstLine.substring(0, 50) + '...' : rawFirstLine || 'Sintesi_ATENA';
                
                try {
                    const res = await fetch('/api/save_note', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            title: noteTitle,
                            content: text,
                            categories: ['Syntheses']
                        })
                    });
                    const data = await res.json().catch(() => ({}));
                    if (res.ok && data.success) {
                        saveBtn.classList.add('saved');
                        saveBtn.innerHTML = `✅ Salvato in [[${data.filename}]]`;
                    } else {
                        saveBtn.disabled = false;
                        saveBtn.innerHTML = '⚠️ Errore salvataggio';
                    }
                } catch (err) {
                    saveBtn.disabled = false;
                    saveBtn.innerHTML = '⚠️ Errore di rete';
                }
            });
            
            actionsDiv.appendChild(saveBtn);
            msgDiv.appendChild(actionsDiv);
        }

        chatContainer.appendChild(msgDiv);
        
        // Scroll verso il basso morbido
        scrollToBottom();
    }


    function showTypingIndicator() {
        const msgDiv = document.createElement('div');
        msgDiv.className = 'message assistant';
        msgDiv.id = 'typing-indicator';
        
        const contentDiv = document.createElement('div');
        contentDiv.className = 'typing-indicator';
        contentDiv.innerHTML = `
            <div class="typing-dot"></div>
            <div class="typing-dot"></div>
            <div class="typing-dot"></div>
        `;
        
        msgDiv.appendChild(contentDiv);
        chatContainer.appendChild(msgDiv);
        scrollToBottom();
    }

    function removeTypingIndicator() {
        const indicator = document.getElementById('typing-indicator');
        if (indicator) {
            indicator.remove();
        }
    }

    function scrollToBottom() {
        chatContainer.scrollTop = chatContainer.scrollHeight;
    }

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        const text = input.value.trim();
        if (!text) return;
        
        // Reset input
        input.value = '';
        input.style.height = 'auto';
        sendBtn.disabled = true;
        
        // Mostra messaggio utente
        addMessage(text, 'user');
        
        // Mostra il loader animato minimalista
        showTypingIndicator();
        
        try {
            const response = await fetch('/api/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message: text })
            });
            
            removeTypingIndicator();
            
            if (response.ok) {
                const data = await response.json();
                addMessage(data.reply, 'assistant');
            } else {
                const errData = await response.json().catch(() => ({}));
                const detail = errData.detail ? ` (${errData.detail})` : '';
                addMessage(`Errore: impossibile contattare il server ATENA${detail}.`, 'assistant');
            }
        } catch (error) {
            removeTypingIndicator();
            addMessage("Errore di rete: " + error.message, 'assistant');
        }
    });
});

"""Public read-only demo gateway. Bind to loopback and tunnel this port only."""
import os
from time import monotonic
from threading import Lock
from collections import deque

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
calls = deque()
lock = Lock()
key = os.environ["DEMO_KEY"]


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@app.post("/ask")
def ask(body: Question):
    with lock:
        now = monotonic()
        while calls and calls[0] < now - 60:
            calls.popleft()
        if len(calls) >= 30:
            raise HTTPException(429, "Please try again in a minute.")
        calls.append(now)
    try:
        result = httpx.post("http://127.0.0.1:8000/v1/query", headers={"X-API-Key": key},
                            json={"question": body.question, "top_k": 1}, timeout=15)
        result.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "The demo is temporarily unavailable.")
    data = result.json()
    return {"answer": data["answer"], "source": data["citations"][0]["title"]}


@app.get("/", response_class=HTMLResponse)
def home():
    return """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>DocQuery | Handbook demo</title>
<style>*{box-sizing:border-box}body{margin:0;background:#eff5ef;color:#183830;font:18px/1.5 'DM Sans',system-ui,sans-serif}main{max-width:720px;margin:10vh auto;padding:24px}h1{font:clamp(44px,8vw,72px)/1.1 Georgia,serif;margin:0}form,article{margin-top:28px;background:white;border:1px solid #c9d8ce;border-radius:12px;padding:24px}textarea{display:block;width:100%;margin:10px 0 16px;padding:12px;font:inherit}button{background:#174936;color:white;border:0;border-radius:6px;padding:12px 20px;font:inherit;cursor:pointer}small{color:#496954}</style>
<main><h1>DocQuery</h1><p>Ask the sample employee handbook about annual leave.</p>
<form><label for=q>Your question</label><textarea id=q required maxlength=500>How many days of annual leave do employees receive?</textarea><button>Ask the handbook</button></form>
<article hidden aria-live=polite><div id=answer></div><small id=source></small></article></main>
<script>document.querySelector('form').onsubmit=async e=>{e.preventDefault();let b=e.target.querySelector('button');b.disabled=true;document.querySelector('article').hidden=false;answer.textContent='Searching…';source.textContent='';try{let r=await fetch('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q.value})});let d=await r.json();answer.textContent=r.ok?d.answer:(typeof d.detail==='string'?d.detail:'Please enter a question.');if(r.ok)source.textContent='Source: '+d.source}catch{answer.textContent='Please try again.'}finally{b.disabled=false}}</script>"""

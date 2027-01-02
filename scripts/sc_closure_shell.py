"""Shared native masthead for pages generated after the SL02 overlay.
Attach before content hashing; preserve all original local navigation and facts.
"""
CSS='<link rel="stylesheet" href="/sl02/shell.css?v=fdg-2027-r2-shell-css-v1">'
JS='<script defer src="/sl02/shell.js?v=fdg-2027-r2-shell-v1"></script>'
SHELL='<div data-fdg-release-shell></div>'
def attach(text):
    if text.count("<body>")!=1 or "data-fdg-release-shell" in text or "/sl02/shell.js" in text:
        raise ValueError("Unexpected closure page shell")
    if "</head>" in text:
        if text.count("</head>")!=1:raise ValueError("Duplicate head")
        text=text.replace("</head>",CSS+JS+"</head>",1)
    else:
        # SC-R2 page uses implicit HTML head; make it explicit without changing its content.
        if '<html lang="pt-BR">' not in text:raise ValueError("Unexpected closure page head")
        text=text.replace('<html lang="pt-BR">','<html lang="pt-BR"><head>',1).replace("<body>",CSS+JS+"</head><body>",1)
    return text.replace("<body>","<body>"+SHELL,1)

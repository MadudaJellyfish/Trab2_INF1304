import json
import requests
from flask import Flask, flash, redirect, render_template, request, url_for

app = Flask(__name__)
app.secret_key = "sebo-2026" 

# URLs das Function URLs das Lambdas
URL_SOLICITAR = "https://oqgibsvqe2s5qw6mea6sbtafr40wechd.lambda-url.us-east-1.on.aws/"
URL_CADASTRAR = "https://t5sis6s4lq4mbahkogsars6cqy0lqcdp.lambda-url.us-east-1.on.aws/"
URL_VENDA = "https://2blld3wrtwigywyzifabpazvtm0ihomt.lambda-url.us-east-1.on.aws/"
URL_ESTOQUE = "https://crjxafgdnrdzm2csobzdbq4qpa0vfudy.lambda-url.us-east-1.on.aws/"


# ---------------------------------------------------------------- Lambdas
def chamar(url, payload=None):
    try:
        if payload is None:
            resp = requests.get(url, timeout=30)
        else:
            resp = requests.post(
                url,
                headers={"Content-Type": "application/json"},
                data=json.dumps(payload),
                timeout=30,
            )
    except Exception as e:
        return None, f"Erro de conexão: {e}"

    try:
        dados = resp.json()
    except ValueError:
        dados = resp.text
    return resp.status_code, dados


def mensagem_erro(status, dados):
    if status is None:
        return dados
    if isinstance(dados, dict) and dados.get("erro"):
        return dados["erro"]
    return f"Erro HTTP {status}"


# ---------------------------------------------------------------- Cliente
@app.route("/", methods=["GET", "POST"])
def cliente():
    if request.method == "POST":
        titulo = request.form.get("titulo", "").strip()
        email = request.form.get("email", "").strip()
        status, dados = chamar(URL_SOLICITAR, {"titulo": titulo, "email": email})

        if status == 200 and dados.get("status") == "disponivel":
            flash(f"“{dados['titulo']}” está disponível. Enviamos um e-mail: "
                  "venha à livraria para efetivar a compra.", "ok")
        elif status == 200 and dados.get("status") == "indisponivel":
            flash(f"“{dados['titulo']}” está sem estoque agora. "
                  "Avisaremos por e-mail quando chegar.", "ok")
        else:
            flash(mensagem_erro(status, dados), "erro")
        return redirect(url_for("cliente"))

    return render_template("cliente.html")


# ---------------------------------------------------------------- Colaborador
@app.route("/colaborador")
def colaborador():
    status, dados = chamar(URL_ESTOQUE)
    if status == 200 and isinstance(dados, list):
        livros = dados
    else:
        livros = []
        flash("Não foi possível carregar o estoque: " + mensagem_erro(status, dados), "erro")
    return render_template("colaborador.html", livros=livros)


@app.route("/colaborador/cadastrar", methods=["POST"])
def cadastrar():
    titulo = request.form.get("titulo", "").strip()
    autor = request.form.get("autor", "").strip()
    try:
        ano_txt = request.form.get("ano", "").strip()
        ano = int(ano_txt) if ano_txt else None
        estoque = int(request.form.get("estoque", "1"))
    except ValueError:
        flash("Ano e quantidade devem ser números inteiros.", "erro")
        return redirect(url_for("colaborador"))

    status, dados = chamar(URL_CADASTRAR, {
        "nome": titulo, "autor": autor, "ano": ano, "estoque": estoque,
    })
    if status == 200:
        avisados = dados.get("clientes_avisados", 0)
        flash(f"“{titulo}” cadastrado. Clientes avisados por e-mail: {avisados}.", "ok")
    else:
        flash(mensagem_erro(status, dados), "erro")
    return redirect(url_for("colaborador"))


@app.route("/colaborador/vender", methods=["POST"])
def vender():
    titulo = request.form.get("titulo", "").strip()
    email = request.form.get("email", "").strip()
    status, dados = chamar(URL_VENDA, {"titulo": titulo, "email": email})
    if status == 200:
        flash(f"Venda de “{titulo}” registrada.", "ok")
    else:
        flash(mensagem_erro(status, dados), "erro")
    return redirect(url_for("colaborador"))


if __name__ == "__main__":
    app.run(debug=True)

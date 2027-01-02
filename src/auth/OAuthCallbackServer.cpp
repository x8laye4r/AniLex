#include "auth/OAuthCallbackServer.h"
#include "Constants.h"

#include <QHostAddress>
#include <QHttpServer>
#include <QHttpServerRequest>
#include <QHttpServerRequest>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTcpServer>
#include <QTimer>

OAuthCallbackServer::OAuthCallbackServer(QObject *parent)
	: QObject(parent) {}

OAuthCallbackServer::~OAuthCallbackServer() {
	this->stop();
}

bool OAuthCallbackServer::start(QString *errorStr) {
	this->stop();

	m_server = new QHttpServer(this);

	this->setupRoutes();

	m_tcpServer = new QTcpServer(this);
	if (!m_tcpServer->listen(QHostAddress::LocalHost, PORT)) {
		if (errorStr) {
			*errorStr = m_tcpServer->errorString();
		}
		this->stop();
		return false;
	}

	if (!m_server->bind(m_tcpServer)) {
		if (errorStr) {
			*errorStr = QStringLiteral("QHttpServer could not be bounded to QTcpServer");
		}
		this->stop();
		return false;
	}

	return true;
}

void OAuthCallbackServer::stop() {
	if (m_tcpServer) {
		m_tcpServer->close();
		m_tcpServer->deleteLater();
		m_tcpServer = nullptr; // for safety point to nullptr
	}
	if (m_server) {
		m_server->deleteLater();
		m_server = nullptr; // same as for m_tcpServer
	}
}

bool OAuthCallbackServer::isRunning() const {
	return m_tcpServer && m_tcpServer->isListening();
}

void OAuthCallbackServer::setupRoutes() {
	m_server->route(QStringLiteral("/callback"), QHttpServerRequest::Method::Get,
	this, [] {
		return QHttpServerResponse(
			QByteArrayLiteral("text/html; charset=utf-8"),
			OAuthCallbackServer::callBackHtml(),
			QHttpServerResponse::StatusCode::Ok
		);
	});

	m_server->route(QStringLiteral("/token"), QHttpServerRequest::Method::Post,
		this, [this](const QHttpServerRequest &request) {
			const QJsonObject json = QJsonDocument::fromJson(request.body()).object();

			if (json.contains(QStringLiteral("error"))) {
				const QString err = json.value(QStringLiteral("error")).toString();
				this->scheduleStop();
				emit error(err);
				return QHttpServerResponse(
					QByteArrayLiteral("text/plain; charset=utf-8"),
					QByteArrayLiteral("Auth error"),
					QHttpServerResponse::StatusCode::BadRequest
				);
			}

			const QString accessToken = json.value(QStringLiteral("access_token")).toString().trimmed();
			if (accessToken.isEmpty()) {
				this->scheduleStop();
				emit error(QStringLiteral("Missing access token"));
				return QHttpServerResponse(
					QByteArrayLiteral("text/plain; charset=utf-8"),
					QByteArrayLiteral("Missing access token"),
					QHttpServerResponse::StatusCode::BadRequest
				);
			}

			this->scheduleStop();
			emit tokenReceived(accessToken);
			return QHttpServerResponse(
				QByteArrayLiteral("text/plain; charset=utf-8"),
				QByteArrayLiteral("Auth token received"),
				QHttpServerResponse::StatusCode::Ok
			);
		});
}

void OAuthCallbackServer::scheduleStop() const {
	QTimer::singleShot(0, this, &OAuthCallbackServer::stop);
}

QByteArray OAuthCallbackServer::callBackHtml() {
	auto jsString = [](const QString &s) {
		return QString(s)
				.replace(QLatin1Char('\\'), QLatin1String("\\\\"))
				.replace(QLatin1Char('"'), QLatin1String("\\\""))
				.replace(QLatin1Char('\n'), QLatin1String("\\n"))
				.replace(QLatin1Char('\r'), QLatin1String("\\r"));
	};

	const QString html = QStringLiteral(R"(<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <title>AniList Login</title>
    <style>

    </style>
</head>
<body>
<div class="container">
    <h2 id="status">%1</h2>
</div>
<script>
    (async () => {
        const status = document.getElementById("status");
        const params = new URLSearchParams(location.hash.slice(1));
        history.replaceState(null, "", location.pathname);

        const payload = params.has("error")
            ? { error: params.get("error") }
            : params.get("access_token")
                ? { access_token: params.get("access_token") }
                : null;

        if (!payload) {
            status.textContent = "%2";
            return;
        }

        try {
            const res = await fetch("/token", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            status.textContent = res.ok
                ? "%3"
                : "%4";
        } catch {
            status.textContent = "%5";
        }
    })();
</script>
</body>
</html>)")
			.arg(tr("Login is running...").toHtmlEscaped(),
					 jsString(tr("No token found")),
					 jsString(tr("Login successful. You can now close this window")),
					 jsString(tr("Error while transferring the access token")),
					 jsString(tr("Connection failed to application")));

	return html.toUtf8();
}

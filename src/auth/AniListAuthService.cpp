#include "auth/AniListAuthService.h"
#include "auth/OAuthCallbackServer.h"

#include <QDesktopServices>
#include <QTimer>
#include <QUrl>
#include <QUrlQuery>

AniListAuthService::AniListAuthService(OAuthCallbackServer *callbackServer, QString clientId, QObject *parent)
	: QObject(parent), m_clientId(std::move(clientId)), m_timeoutTimer(new QTimer(this)), m_callbackServer(callbackServer) {
	m_timeoutTimer->setSingleShot(true);

	this->setupConnections();
}

void AniListAuthService::startLogin() {
	this->cleanEverything();

	QString startError;
	if (!m_callbackServer->start(&startError)) {
		emit authFailed(QStringLiteral("Local OAuth-Server couldn't start: %1").arg(startError));
		return;
	}

	QUrl authUrl(ANILIST_AUTH_URL);
	QUrlQuery query;
	query.addQueryItem(QStringLiteral("client_id"), m_clientId);
	query.addQueryItem(QStringLiteral("response_type"), QStringLiteral("token"));
	authUrl.setQuery(query);

	if (!QDesktopServices::openUrl(authUrl)) {
		this->cleanEverything();
		// TODO: maybe give user the urls and let themselves enter the URL
		emit authFailed(QStringLiteral("Couldn't open Default Browser."));
		return;
	}

	m_timeoutTimer->start(120000);
}

void AniListAuthService::cancelLogin() const {
	this->cleanEverything();
}

void AniListAuthService::cleanEverything() const {
	m_timeoutTimer->stop();
	m_callbackServer->stop();
}

void AniListAuthService::setupConnections() {
	connect(m_timeoutTimer, &QTimer::timeout, this, [this]() {
		this->cleanEverything();
		emit authFailed(QStringLiteral("Login took too long"));
	});

	connect(m_callbackServer, &OAuthCallbackServer::tokenReceived, this, [this](const QString &token) {
		m_timeoutTimer->stop();
		emit tokenReceived(token);
	});

	connect(m_callbackServer, &OAuthCallbackServer::error, this, [this](const QString &error) {
		m_timeoutTimer->stop();
		emit authFailed(error);
	});
}

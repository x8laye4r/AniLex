#include "auth/AuthController.h"

#include "auth/AniListAuthService.h"
#include "Keyring.h"

AuthController::AuthController(AniListAuthService *authService, Keyring *keyring, QObject *parent)
	: QObject(parent), m_authService(authService), m_keyring(keyring) {
	this->setupConnection();
}

void AuthController::restoreSession() const {
	m_keyring->readKey(QStringLiteral("token"));
}

void AuthController::login() {
	if (m_state == State::LoggingIn) {
		return;
	}
	this->setState(State::LoggedIn);
	m_authService->startLogin();
}

void AuthController::logout() {
	m_authService->cancelLogin();
	m_pendingToken.clear();
	m_keyring->deleteKey(QStringLiteral("token"));
}

AuthController::State AuthController::state() const {
	return m_state;
}

void AuthController::setState(State state) {
	if (m_state == state) {
		return;
	}
	m_state = state;
	emit stateChanged(state);
}

void AuthController::setupConnection() {
	connect(m_authService, &AniListAuthService::tokenReceived, this, [this](const QString &token) {
		m_pendingToken = token;
		m_keyring->writeKey(token, QStringLiteral("token"));
	});

	connect(m_authService, &AniListAuthService::authFailed, this, [this](const QString &error) {
		this->setState(State::LoggedOut);
		emit errorOccurred(error);
	});

	connect(m_keyring, &Keyring::keyStored, this, [this]() {
		// TODO: give access token to AniListGraphQLClient - m_client->setAccessToken(m_pendingToken);
		m_pendingToken.clear();
		this->setState(State::LoggedIn);
	});

	connect(m_keyring, &Keyring::keyRead, this, [this](const QString &key, const QString &token) {
		// TODO: give access token to AniListGraphQLClient - m_client->setAccessToken(m_pendingToken);
		setState(State::LoggedIn);
	});

	connect(m_keyring, &Keyring::error, this, [this](const QString &error) {
		this->setState(State::LoggedOut);
		m_pendingToken.clear();
		emit errorOccurred(QStringLiteral("Keyring Error: %1").arg(error));
	});

	connect(m_keyring, &Keyring::keyDeleted, this, [this]() {
		this->setState(State::LoggedOut);
		// TODO: set access token in AniListGraphQLClient to "" - m_client->setAccessToken(QStringLiteral(""));
	});
}

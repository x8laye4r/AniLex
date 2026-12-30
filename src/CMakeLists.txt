add_library(anilex_sources SHARED
        # sources
        main.cpp

        # includes
        ../include/EnumConverter.hpp
        ../include/generated/GraphQLCommon.h
        ../include/generated/GraphQLInputs.h
        ../include/generated/GraphQLFragments.h
        ../include/generated/operations/GenreTagCollectionQuery.h
        ../include/generated/operations/MediaTagCollectionQuery.h
        ../include/generated/operations/ToggleLikeMutation.h
        ../include/generated/operations/ActivityDetailsQuery.h
        ../include/generated/operations/ActivityFeedQuery.h
        ../include/generated/operations/DeleteActivityMutation.h
        ../include/generated/operations/DeleteActivityReplyMutation.h
        ../include/generated/operations/SaveActivityReplyMutation.h
        ../include/generated/operations/SaveMessageActivityMutation.h
        ../include/generated/operations/SaveTextActivityMutation.h
        ../include/generated/operations/ToggleActivityPinMutation.h
        ../include/generated/operations/ToggleActivitySubscriptionMutation.h
        ../include/generated/operations/GetCharacterDetailsQuery.h
        ../include/generated/operations/SearchCharacterQuery.h
        ../include/generated/operations/GetUserFavoriteAnimeQuery.h
        ../include/generated/operations/GetUserFavoriteCharacterQuery.h
        ../include/generated/operations/GetUserFavoriteMangaQuery.h
        ../include/generated/operations/GetUserFavoriteStaffQuery.h
        ../include/generated/operations/GetUserFavoriteStudioQuery.h
        ../include/generated/operations/ToggleFavoriteMutation.h
        ../include/generated/operations/DeleteMediaListMutation.h
        ../include/generated/operations/GetMediaCharactersQuery.h
        ../include/generated/operations/GetMediaDetailsQuery.h
        ../include/generated/operations/GetMediaRecomRelatQuery.h
        ../include/generated/operations/GetMediaStaffQuery.h
        ../include/generated/operations/GetMediaStatsQuery.h
        ../include/generated/operations/SaveMediaListMutation.h
        ../include/generated/operations/SearchAnimeQuery.h
        ../include/generated/operations/SearchMangaQuery.h
        ../include/generated/operations/FollowerListQuery.h
        ../include/generated/operations/FollowingListQuery.h
        ../include/generated/operations/ToggleFollowMutation.h
        ../include/generated/operations/GetReviewDetailsQuery.h
        ../include/generated/operations/MediaTrends.h
        ../include/generated/operations/RateReviewMutation.h
        ../include/generated/operations/GetStaffCharactersQuery.h
        ../include/generated/operations/GetStaffDetailsQuery.h
        ../include/generated/operations/StaffMedia.h
        ../include/generated/operations/SearchStaffQuery.h
        ../include/generated/operations/GetStudioInfoQuery.h
        ../include/generated/operations/SearchStudioQuery.h
        ../include/generated/operations/DeleteThreadCommentMutation.h
        ../include/generated/operations/DeleteThreadMutation.h
        ../include/generated/operations/GetCommentsOfThreadQuery.h
        ../include/generated/operations/GetThreadsQuery.h
        ../include/generated/operations/ToggleThreadSubscriptionMutation.h
        ../include/generated/operations/UpdateThreadMutation.h
        ../include/generated/operations/CreateCustomListMutation.h
        ../include/generated/operations/DeleteCustomListMutation.h
        ../include/generated/operations/GetUnreadNotificationsQuery.h
        ../include/generated/operations/UserNotificationsQuery.h
        ../include/generated/operations/GetUserOptionsQuery.h
        ../include/generated/operations/GetUserProfile.h
        ../include/generated/operations/SearchUserQuery.h
        ../include/generated/operations/UserStatsAnimeOverview.h
        ../include/generated/operations/UserStatsMangaOverview.h
        ../include/generated/operations/GetStaffAnimeQuery.h
        ../include/generated/operations/GetStaffMangaQuery.h
        ../include/generated/operations/GetStudiosAnimeQuery.h
        ../include/generated/operations/GetUserStatsQuery.h
        ../include/generated/operations/GetVoiceActorsQuery.h
        ../include/generated/operations/GetViewerQuery.h
        ../include/generated/GraphQL.h
        ../include/generated/GraphQLEnums.h
)

target_include_directories(anilex_sources PUBLIC
        "${CMAKE_SOURCE_DIR}/include"
)

target_link_libraries(anilex_sources PUBLIC
        Qt6::Core
        Qt6::Gui
        Qt6::Widgets
        Qt6::Network
        Qt6::Svg
        Qt6Keychain::Qt6Keychain
)

qt_add_executable(${PROJECT_NAME} main.cpp)

target_link_libraries(${PROJECT_NAME} PRIVATE anilex_sources)

# Collect every GraphQL document from the api tree instead of listing them by
# hand. Operations are moved/renamed regularly, so a hard-coded list keeps
# going stale and breaks the CMake configure step. CONFIGURE_DEPENDS makes
# CMake re-run when documents are added or removed.
file(GLOB_RECURSE GRAPHQL_RESOURCE_FILES
        CONFIGURE_DEPENDS
        "${CMAKE_CURRENT_SOURCE_DIR}/api/*.graphql"
)

qt_add_resources(${PROJECT_NAME} "graphql_queries"
        PREFIX "/graphql"
        BASE "${CMAKE_CURRENT_SOURCE_DIR}/api"
        FILES ${GRAPHQL_RESOURCE_FILES}
)

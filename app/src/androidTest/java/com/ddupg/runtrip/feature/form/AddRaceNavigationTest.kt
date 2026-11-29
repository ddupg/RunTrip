package com.ddupg.runtrip.feature.form

import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasScrollToNodeAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToIndex
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeDown
import androidx.compose.ui.test.swipeUp
import androidx.compose.ui.text.AnnotatedString
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.ddupg.runtrip.MainActivity
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class AddRaceNavigationTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    @Test
    fun swipingKeepsFormOpenAndOnlyConfirmedDiscardClearsDraft() {
        val draftName = "未保存的比赛"
        val addRace = compose.onNodeWithContentDescription("添加比赛")
        val title = compose.onNodeWithText("添加比赛")
        val name = compose.onNodeWithText("比赛名称")
        val back = compose.onNodeWithContentDescription("返回")
        val form = compose.onNode(
            hasScrollToNodeAction() and SemanticsMatcher.keyIsDefined(SemanticsProperties.VerticalScrollAxisRange),
        )

        addRace.performClick()
        title.assertIsDisplayed()
        compose.onNodeWithText("比赛").assertDoesNotExist()
        name.performTextReplacement(draftName)

        form.performScrollToNode(hasText("备注"))
        form.performTouchInput { swipeUp() }
        compose.onNodeWithText("备注").assertIsDisplayed()
        form.performTouchInput { swipeDown() }
        form.performScrollToIndex(0)
        form.performTouchInput { swipeDown() }
        title.assertIsDisplayed()

        back.performClick()
        compose.onNodeWithText("放弃修改？").assertIsDisplayed()
        compose.onNodeWithText("继续填写").performClick()
        name.assert(SemanticsMatcher.expectValue(SemanticsProperties.EditableText, AnnotatedString(draftName)))

        compose.activityRule.scenario.onActivity { it.onBackPressedDispatcher.onBackPressed() }
        compose.onNodeWithText("放弃修改").performClick()
        addRace.assertIsDisplayed().performClick()
        name.assert(SemanticsMatcher.expectValue(SemanticsProperties.EditableText, AnnotatedString("")))
        back.performClick()
        addRace.assertIsDisplayed()
    }
}
